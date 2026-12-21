# hotdocs-criterion: sha256:09ea1e450fd197422bf5e190f85b233705efa994d2c7321ea278a6b67e980668
import importlib.util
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


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _column(name, type_text, nullable, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, original_file_path):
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


def _manifest_dict(mt, project_name, nodes):
    return {
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def test_ac_plan_010_widening_string_is_one_safe_alter_column_type_step():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    entity_id = "entity.shop.t"
    manifest = mt.manifest_from_dict(
        _manifest_dict(
            mt,
            "shop",
            {
                entity_id: _node(
                    entity_id,
                    "entity",
                    "shop",
                    [
                        _column("id", "bigint", False),
                        _column("note", "string(40)", True),
                    ],
                    "models/t.yml",
                )
            },
        )
    )
    catalog_id = "table.core.t"
    catalog = mt.manifest_from_dict(
        _manifest_dict(
            mt,
            None,
            {
                catalog_id: _node(
                    catalog_id,
                    "table",
                    None,
                    [
                        _column("id", "bigint", False, "BIGINT"),
                        _column("note", "string(20)", True, "VARCHAR(20)"),
                    ],
                    None,
                )
            },
        )
    )

    p = migration_planner.plan(manifest, catalog, dc.BaseDialect())

    steps = list(field(p, "steps"))
    alter_steps = [s for s in steps if field(s, "kind") == "alter_column_type"]
    assert len(alter_steps) == 1, [field(s, "kind") for s in steps]
    step = alter_steps[0]
    assert field(step, "classification") == "safe"

    expected_dialect = dc.BaseDialect().bind(manifest)
    entity = field(field(manifest, "nodes"), entity_id)
    note_col = [c for c in field(entity, "columns") if field(c, "name") == "note"][0]
    expected = expected_dialect.alter_column_type(entity, note_col)
    assert isinstance(expected, list)
    assert len(expected) == 1, expected
    assert field(step, "sql") == expected[0]