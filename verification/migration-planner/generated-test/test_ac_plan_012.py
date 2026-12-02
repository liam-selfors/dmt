# hotdocs-criterion: sha256:d1790470bb093b34b62e7af269944add69a2b3d8299de98c85b21ad12fbe5e10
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, description, meta=None):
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
        "meta": meta or {},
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


def _manifest_dict(project_name, nodes):
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def _sql_text(step):
    sql = field(step, "sql")
    if isinstance(sql, (list, tuple)):
        return "\n".join(sql)
    return sql


def _is_orders(step):
    return (
        field(step, "relation_key") == "core.orders"
        or field(step, "unique_id") == "entity.shop.orders"
    )


def test_ac_plan_012_phase_order_schema_create_and_metadata_only_for_existing():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    catalog = manifest_types.manifest_from_dict(_manifest_dict(None, [
        _node(
            "table.core.orders", "table", None, "orders", None, "core", "Old",
            [_column("id", "integer", "", {"physical_type": "INTEGER"})],
            [], None,
        ),
    ]))
    manifest = manifest_types.manifest_from_dict(_manifest_dict("shop", [
        _node(
            "entity.shop.orders", "entity", "shop", "orders", None, "core", "New",
            [_column("id", "integer", "Key")],
            [{"privilege": "select", "to": ["analyst"]}],
            "models/orders.yml",
        ),
        _node(
            "entity.shop.wh_items", "entity", "shop", "wh_items", "wh", "core", "",
            [_column("id", "integer", "")],
            [], "models/wh_items.yml",
        ),
    ]))

    dialect = dialect_core.BaseDialect()
    p = migration_planner.plan(manifest, catalog, dialect, previous=None)
    steps = list(field(p, "steps"))
    assert len(steps) >= 2

    first = steps[0]
    assert field(first, "phase") == "create_schema"
    assert field(first, "kind") == "create_schema"
    assert _sql_text(first).strip() == "CREATE SCHEMA IF NOT EXISTS wh.core"

    second = steps[1]
    assert field(second, "phase") == "create_table"
    assert field(second, "kind") == "create_table"
    assert field(second, "unique_id") == "entity.shop.wh_items"
    assert "CREATE TABLE wh.core.wh_items" in _sql_text(second)

    metadata_orders = [
        s for s in steps if field(s, "phase") == "metadata" and _is_orders(s)
    ]
    assert len(metadata_orders) == 3
    assert [_sql_text(s).strip() for s in metadata_orders] == [
        "COMMENT ON TABLE core.orders IS 'New'",
        "COMMENT ON COLUMN core.orders.id IS 'Key'",
        "GRANT SELECT ON TABLE core.orders TO analyst",
    ]

    for s in steps:
        sql = _sql_text(s)
        assert "DROP TABLE core.orders" not in sql
        assert "CREATE TABLE core.orders" not in sql
        assert "orders__dmt_new" not in sql
        if _is_orders(s):
            assert field(s, "kind") not in ("drop_table", "rebuild_table", "create_table")
            assert field(s, "phase") not in ("rebuild", "create_table", "drop")