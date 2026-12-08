# hotdocs-criterion: sha256:e0a352fd4cdbae4ab92a4bdefcfef375edbce838382458e0e6f95737f5a6cae8
"""AC-PLAN-012: phase order across create_schema, create_table and metadata.

Covers: R-PLAN-003
"""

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


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, description):
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, database, schema, description,
          columns, grants, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": database,
        "schema": schema,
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
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": grants,
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _build():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    catalog_col = _column("id", "integer", "")
    catalog_col["meta"] = {"physical_type": "INTEGER"}
    catalog_dict = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.orders": _node(
                "table.core.orders", "table", None, "orders", None, "core", "Old",
                [catalog_col], [], None,
            ),
        },
    }
    manifest_dict = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": _node(
                "entity.shop.orders", "entity", "shop", "orders", None, "core", "New",
                [_column("id", "integer", "Key")],
                [{"privilege": "select", "to": ["analyst"]}],
                "models/orders.yml",
            ),
            "entity.shop.wh_items": _node(
                "entity.shop.wh_items", "entity", "shop", "wh_items", "wh", "core", "",
                [_column("id", "integer", "")], [],
                "models/wh_items.yml",
            ),
        },
    }
    manifest = mt.manifest_from_dict(manifest_dict)
    catalog = mt.manifest_from_dict(catalog_dict)
    dialect = dc.BaseDialect()
    return manifest, catalog, dialect


def _plan():
    manifest, catalog, dialect = _build()
    return migration_planner.plan(
        manifest, catalog, dialect, previous=None, repo_root=str(_gen_dir().parent)
    )


def _steps(p):
    return list(field(p, "steps"))


def test_first_step_is_create_schema_then_create_table_of_wh_items():
    steps = _steps(_plan())
    assert len(steps) >= 2
    first = steps[0]
    assert field(first, "phase") == "create_schema"
    assert field(first, "kind") == "create_schema"
    assert field(first, "sql") == "CREATE SCHEMA IF NOT EXISTS wh.core"

    second = steps[1]
    assert field(second, "phase") == "create_table"
    assert field(second, "kind") == "create_table"
    assert field(second, "unique_id") == "entity.shop.wh_items"
    assert field(second, "sql").startswith("CREATE TABLE wh.core.wh_items (")

    create_schema_steps = [s for s in steps if field(s, "phase") == "create_schema"]
    assert len(create_schema_steps) == 1


def test_metadata_phase_holds_two_comments_then_grant():
    steps = _steps(_plan())
    metadata = [s for s in steps if field(s, "phase") == "metadata"]
    assert len(metadata) == 3, [field(s, "sql") for s in metadata]
    for s in metadata:
        assert field(s, "unique_id") == "entity.shop.orders"
    sqls = [field(s, "sql") for s in metadata]
    assert set(sqls[:2]) == {
        "COMMENT ON TABLE core.orders IS 'New'",
        "COMMENT ON COLUMN core.orders.id IS 'Key'",
    }
    assert sqls[2] == "GRANT SELECT ON TABLE core.orders TO analyst"


def test_no_step_drops_or_recreates_orders():
    steps = _steps(_plan())
    for s in steps:
        kind = field(s, "kind")
        phase = field(s, "phase")
        uid = field(s, "unique_id")
        rkey = field(s, "relation_key")
        sql = field(s, "sql")
        is_orders = uid in ("entity.shop.orders", "table.core.orders") or rkey == "core.orders"
        if is_orders:
            assert kind not in ("drop_table", "rebuild_table", "rebuild", "create_table"), kind
            assert phase not in ("rebuild", "drop", "create_table"), phase
        assert "DROP TABLE core.orders" not in sql
        assert "CREATE TABLE core.orders" not in sql
        assert "orders__dmt_new" not in sql