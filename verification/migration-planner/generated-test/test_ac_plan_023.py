# hotdocs-criterion: sha256:1a6ebd7211cf8dff03c49556518ba24d8d5bbafe4fbdc4b6eeb455ea9b623bfe
"""AC-PLAN-023: a rebuild that only widens an accepted-values check is safe (R-PLAN-016)."""

import copy
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    found = []
    try:
        for p in Path(migration_planner.__file__).resolve().parents:
            if p.name == "gen":
                found.append(p)
                break
    except Exception:
        pass
    for p in Path(__file__).resolve().parents:
        if p.name == "gen":
            found.append(p)
            break
        if (p / "gen").is_dir():
            found.append(p / "gen")
    if (Path.cwd() / "gen").is_dir():
        found.append(Path.cwd() / "gen")
    return found


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            existing = sys.modules.get(module_name)
            if existing is not None:
                existing_file = getattr(existing, "__file__", None)
                if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                    return existing
            return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _lake_dialect_class():
    dialect_core = _dep("dialect-core")

    class LakeDialect(dialect_core.BaseDialect):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", constraint_names=False
            )

        def drop_constraint(self, n, kind, name):
            raise dialect_core.UnsupportedOperation(
                "drop_constraint is not supported on lake"
            )

    return LakeDialect


def _column(name, type_, *, accepted_values=None, nullable=True, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": accepted_values,
        "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, checks, description, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest_dict(mt, project_name, nodes):
    return {
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def _catalog(mt):
    node = _node(
        "table.core.t",
        "table",
        None,
        [
            _column("id", "integer", physical="INTEGER"),
            _column("kind", "string", physical="VARCHAR"),
        ],
        [{"name": "t_kind_check", "expression": "(kind IN ('a', 'b'))", "enforcement": "auto"}],
        "",
        None,
    )
    return mt.manifest_from_dict(_manifest_dict(mt, None, {"table.core.t": node}))


def _manifest(mt, with_note=False, description=""):
    columns = [
        _column("id", "integer"),
        _column("kind", "string", accepted_values=["a", "b", "c"]),
    ]
    if with_note:
        columns.append(_column("note", "string", nullable=True))
    node = _node(
        "entity.shop.t",
        "entity",
        "shop",
        columns,
        [],
        description,
        "models/t.yml",
    )
    return mt.manifest_from_dict(_manifest_dict(mt, "shop", {"entity.shop.t": node}))


def test_widening_accepted_values_rebuild_is_safe():
    mt = _dep("manifest-types")
    LakeDialect = _lake_dialect_class()
    manifest = _manifest(mt)
    catalog = _catalog(mt)
    p = migration_planner.plan(copy.deepcopy(manifest), copy.deepcopy(catalog), LakeDialect())

    steps = list(field(p, "steps"))
    assert steps, "expected rebuild steps"
    for step in steps:
        assert field(step, "kind") == "rebuild_table"
        assert field(step, "classification") == "safe"

    assert field(p, "has_destructive") is False
    summary = field(p, "summary")
    assert field(summary, "safe") == 1
    assert field(summary, "destructive") == 0

    modes = field(p, "enforcement")["entity.shop.t"]
    expected_dialect = LakeDialect()
    expected_dialect.bind(copy.deepcopy(manifest))
    expected_sql = expected_dialect.rebuild_table(
        copy.deepcopy(field(catalog, "nodes")["table.core.t"]),
        copy.deepcopy(field(manifest, "nodes")["entity.shop.t"]),
        dict(modes),
    )
    assert [field(step, "sql") for step in steps] == list(expected_sql)

    warnings = list(field(p, "warnings"))
    assert any(
        "core.t" in w and "drop_constraint not supported on lake" in w for w in warnings
    ), warnings


def test_rebuild_with_nullable_column_and_comment_is_safe():
    mt = _dep("manifest-types")
    LakeDialect = _lake_dialect_class()
    manifest = _manifest(mt, with_note=True, description="The t table")
    catalog = _catalog(mt)
    p = migration_planner.plan(manifest, catalog, LakeDialect())

    steps = list(field(p, "steps"))
    rebuild_steps = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild_steps, "expected rebuild steps"
    for step in rebuild_steps:
        assert field(step, "classification") == "safe"
    assert field(p, "has_destructive") is False