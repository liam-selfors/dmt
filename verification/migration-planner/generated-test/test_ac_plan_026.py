# hotdocs-criterion: sha256:2f6e6fbbad4bbe641b3703f8b4cf945271016c004166facf98b139bada4b71db
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _planner_paths():
    out = []
    f = getattr(migration_planner, "__file__", None)
    if f:
        out.append(Path(f).resolve())
    for p in list(getattr(migration_planner, "__path__", []) or []):
        out.append(Path(p).resolve())
    return out


def _gen_dirs():
    dirs = []
    for p in _planner_paths():
        for parent in [p] + list(p.parents):
            if parent.name == "gen" and parent not in dirs:
                dirs.append(parent)
    cwd_gen = Path(os.getcwd()).resolve() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in dirs:
        dirs.append(cwd_gen)
    return dirs


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_dep(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    path = _dep_path(slug)
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


def make_dialect(dialect_core, calls):
    base_cls = dialect_core.BaseDialect

    class RecordingDialect(base_cls):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = dataclasses.replace(
                base_cls.capabilities if hasattr(base_cls, "capabilities") else base_cls().capabilities,
                dialect="duckdb",
            )

        def alter_column_type(self, n, c, *, old=None):
            calls.append(
                (
                    field(c, "name"),
                    None if old is None else (field(old, "name"), field(old, "type")),
                )
            )
            return super().alter_column_type(n, c, old=old)

    return RecordingDialect()


def column(name, type_text, *, renamed_from=None, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": renamed_from,
    }


def node(unique_id, resource_type, package, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def manifest(manifest_types, project_name, nodes):
    return manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def catalog(manifest_types):
    return manifest(
        manifest_types,
        None,
        [
            node(
                "table.core.t",
                "table",
                None,
                [column("CODE", "string(10)", physical="VARCHAR(10)")],
                None,
            )
        ],
    )


def desired(manifest_types, col):
    return manifest(
        manifest_types,
        "shop",
        [node("entity.shop.t", "entity", "shop", [col], "models/t.yml")],
    )


def test_ac_plan_026_alter_column_type_gets_catalog_column_as_old():
    dialect_core = _load_dep("dialect-core", "BaseDialect")
    manifest_types = _load_dep("manifest-types", "manifest_from_dict")

    calls = []
    dialect = make_dialect(dialect_core, calls)
    p = migration_planner.plan(
        desired(manifest_types, column("code", "string(20)")),
        catalog(manifest_types),
        dialect,
    )
    assert calls == [("code", ("CODE", "string(10)"))]
    steps = field(p, "steps")
    assert all(field(s, "kind") != "rebuild_table" for s in steps)

    del calls[:]
    dialect2 = make_dialect(dialect_core, calls)
    migration_planner.plan(
        desired(manifest_types, column("label", "string(20)", renamed_from="code")),
        catalog(manifest_types),
        dialect2,
    )
    assert calls == [("label", ("CODE", "string(10)"))]