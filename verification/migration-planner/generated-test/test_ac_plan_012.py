# hotdocs-criterion: sha256:02ca5cacb1951491bf7b921214c8af1e6dfc75286b3a21f8ec646812d73f37e5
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


def _dep(slug):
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


def _column(name, type_text, description=""):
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


def _sql_text(step):
    sql = field(step, "sql")
    if isinstance(sql, (list, tuple)):
        return "\n".join(str(s) for s in sql)
    return sql


def _build():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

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
    return migration_planner.plan(manifest, catalog, dialect, previous=None)


def test_ac_plan_012_create_schema_first_and_metadata_steps_for_existing_table():
    p = _build()
    steps = list(field(p, "steps"))
    assert len(steps) >= 2

    first = steps[0]
    assert field(first, "phase") == "create_schema"
    assert field(first, "kind") == "create_schema"
    assert _sql_text(first) == "CREATE SCHEMA IF NOT EXISTS wh.core"

    second = steps[1]
    assert field(second, "phase") == "create_table"
    assert field(second, "kind") == "create_table"
    assert field(second, "unique_id") == "entity.shop.wh_items"
    assert _sql_text(second).startswith("CREATE TABLE wh.core.wh_items (")

    # Only one create_schema step (one distinct schema/database being created).
    assert [field(s, "phase") for s in steps].count("create_schema") == 1

    metadata_orders = [
        s for s in steps
        if field(s, "phase") == "metadata"
        and field(s, "unique_id") == "entity.shop.orders"
    ]
    assert [_sql_text(s) for s in metadata_orders] == [
        "COMMENT ON TABLE core.orders IS 'New'",
        "COMMENT ON COLUMN core.orders.id IS 'Key'",
        "GRANT SELECT ON TABLE core.orders TO analyst",
    ]

    all_metadata = [s for s in steps if field(s, "phase") == "metadata"]
    assert len(all_metadata) == 3

    for s in steps:
        sql = _sql_text(s)
        uid = field(s, "unique_id")
        rel = field(s, "relation_key")
        is_orders = uid in ("entity.shop.orders", "table.core.orders") or rel == "core.orders"
        if is_orders:
            assert field(s, "phase") not in ("create_table", "rebuild", "drop"), s
            assert field(s, "kind") not in ("create_table", "drop_table", "rebuild_table", "rebuild"), s
        assert "DROP TABLE core.orders" not in sql
        assert "CREATE TABLE core.orders" not in sql
        assert "core.orders__dmt_new" not in sql