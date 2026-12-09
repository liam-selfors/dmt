# hotdocs-criterion: sha256:594819774b4bd517aa1f2b8bd9ae3a5b304a4337ecf3208599877dcdd13347d5
"""AC-PLAN-012: phase order for a new schema's table plus metadata-only changes.

Covers: R-PLAN-003
"""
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


def _build():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    catalog_node = _node(
        "table.core.orders", "table", None, "orders", None, "core", "Old",
        [_column("id", "integer", "")], [], None,
    )
    catalog = mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.orders": catalog_node},
    })

    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders", None, "core", "New",
        [_column("id", "integer", "Key")],
        [{"privilege": "select", "to": ["analyst"]}],
        "models/orders.yml",
    )
    wh_items = _node(
        "entity.shop.wh_items", "entity", "shop", "wh_items", "wh", "core", "",
        [_column("id", "integer", "")], [], "models/wh_items.yml",
    )
    manifest = mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": orders, "entity.shop.wh_items": wh_items},
    })
    return manifest, catalog, dc.BaseDialect()


def _sql(step):
    return field(step, "sql").strip().rstrip(";").strip()


def test_ac_plan_012_phase_order_and_metadata_only_changes():
    manifest, catalog, dialect = _build()
    p = migration_planner.plan(manifest, catalog, dialect)
    steps = list(field(p, "steps"))
    assert len(steps) >= 2, [(field(s, "phase"), _sql(s)) for s in steps]

    first = steps[0]
    assert field(first, "phase") == "create_schema"
    assert field(first, "kind") == "create_schema"
    assert _sql(first) == "CREATE SCHEMA IF NOT EXISTS wh.core"

    second = steps[1]
    assert field(second, "phase") == "create_table"
    assert field(second, "kind") == "create_table"
    assert field(second, "unique_id") == "entity.shop.wh_items"
    assert _sql(second).startswith("CREATE TABLE wh.core.wh_items")

    metadata = [s for s in steps if field(s, "phase") == "metadata"]
    for s in metadata:
        assert field(s, "unique_id") == "entity.shop.orders", _sql(s)
    assert [_sql(s) for s in metadata] == [
        "COMMENT ON TABLE core.orders IS 'New'",
        "COMMENT ON COLUMN core.orders.id IS 'Key'",
        "GRANT SELECT ON TABLE core.orders TO analyst",
    ]

    for s in steps:
        sql = _sql(s)
        kind = field(s, "kind")
        uid = field(s, "unique_id")
        relation_key = field(s, "relation_key")
        is_orders = uid in ("entity.shop.orders", "table.core.orders") or relation_key == "core.orders"
        if is_orders:
            assert kind not in ("drop_table", "rebuild_table", "create_table"), (kind, sql)
            assert field(s, "phase") not in ("rebuild", "create_table", "drop"), (kind, sql)
        assert not sql.upper().startswith("DROP TABLE CORE.ORDERS"), sql
        assert not sql.upper().startswith("CREATE TABLE CORE.ORDERS"), sql
        assert "CORE.ORDERS__DMT_NEW" not in sql.upper(), sql