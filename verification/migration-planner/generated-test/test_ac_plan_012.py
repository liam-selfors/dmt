# hotdocs-criterion: sha256:e564864d846a6ca453d756f0292b8ebe3fcd0a48c522d74cb9caf6fab65e2fea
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, description="", meta=None):
    return {
        "name": name,
        "type": type_,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta or {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, schema, database, description,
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


def _manifest_dict(project_name, nodes, manifest_types):
    return {
        "metadata": manifest_types.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def _build():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    catalog_orders = _node(
        "table.core.orders", "table", None, "orders", "core", None, "Old",
        [_column("id", "integer", "", {"physical_type": "INTEGER"})],
        [], None,
    )
    catalog = manifest_types.manifest_from_dict(
        _manifest_dict(None, [catalog_orders], manifest_types)
    )

    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders", "core", None, "New",
        [_column("id", "integer", "Key")],
        [{"privilege": "select", "to": ["analyst"]}],
        "models/orders.yml",
    )
    wh_items = _node(
        "entity.shop.wh_items", "entity", "shop", "wh_items", "core", "wh", "",
        [_column("id", "integer")],
        [], "models/wh_items.yml",
    )
    manifest = manifest_types.manifest_from_dict(
        _manifest_dict("shop", [orders, wh_items], manifest_types)
    )

    dialect = dialect_core.BaseDialect()
    return manifest, catalog, dialect


def test_ac_plan_012_phase_order_schema_create_and_metadata():
    manifest, catalog, dialect = _build()

    p = migration_planner.plan(manifest, catalog, dialect)
    steps = list(field(p, "steps"))
    assert len(steps) >= 2, [field(s, "sql") for s in steps]

    # First step: create_schema for wh.core
    first = steps[0]
    assert field(first, "kind") == "create_schema"
    assert field(first, "phase") == "create_schema"
    assert field(first, "sql") == "CREATE SCHEMA IF NOT EXISTS wh.core"

    # Only one schema needs creating (core.orders already exists)
    schema_steps = [s for s in steps if field(s, "phase") == "create_schema"]
    assert len(schema_steps) == 1, [field(s, "sql") for s in schema_steps]

    # Followed by the create_table step of wh.core.wh_items
    second = steps[1]
    assert field(second, "kind") == "create_table"
    assert field(second, "phase") == "create_table"
    assert field(second, "unique_id") == "entity.shop.wh_items"
    assert field(second, "relation_key") == "wh.core.wh_items"
    assert field(second, "sql").startswith("CREATE TABLE wh.core.wh_items (")

    # Metadata phase: exactly three orders steps, comments before grant
    metadata_orders = [
        s for s in steps
        if field(s, "phase") == "metadata"
        and field(s, "unique_id") == "entity.shop.orders"
    ]
    assert [field(s, "sql") for s in metadata_orders] == [
        "COMMENT ON TABLE core.orders IS 'New'",
        "COMMENT ON COLUMN core.orders.id IS 'Key'",
        "GRANT SELECT ON TABLE core.orders TO analyst",
    ]

    # No step drops or recreates core.orders
    for s in steps:
        sql = field(s, "sql")
        assert "DROP TABLE core.orders" not in sql, sql
        assert "CREATE TABLE core.orders" not in sql, sql
        assert "core.orders__dmt_new" not in sql, sql
        assert "orders__dmt_new" not in sql, sql
        if field(s, "relation_key") == "core.orders" or field(s, "unique_id") in (
            "entity.shop.orders",
            "table.core.orders",
        ):
            assert field(s, "kind") not in (
                "drop_table", "rebuild_table", "create_table",
            ), (field(s, "kind"), sql)
            assert field(s, "phase") not in ("create_table", "rebuild", "drop"), (
                field(s, "phase"), sql,
            )