# hotdocs-criterion: sha256:4171433902a16e70b117779b77d25fb76f7598e12dfb65ace3d9daf377a7b220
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, description):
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
        "meta": {},
        "renamed_from": None,
    }


def _entity(name, database, schema, description, columns, grants, path):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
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
        "original_file_path": path,
    }


def _build_inputs():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    catalog_dialect = dialect_core.BaseDialect()
    rows = {
        "tables": [{"table_schema": "core", "table_name": "orders", "comment": "Old"}],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "INTEGER",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            }
        ],
        "key_constraints": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
    }
    catalog = catalog_dialect.build_catalog(rows)

    manifest_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": _entity(
                "orders",
                None,
                "core",
                "New",
                [_column("id", "integer", "Key")],
                [{"privilege": "select", "to": ["analyst"]}],
                "models/orders.yml",
            ),
            "entity.shop.wh_items": _entity(
                "wh_items",
                "wh",
                "core",
                "",
                [_column("id", "integer", "")],
                [],
                "models/wh_items.yml",
            ),
        },
    }
    manifest = manifest_types.manifest_from_dict(manifest_dict)
    dialect = dialect_core.BaseDialect()
    return manifest, catalog, dialect


def test_ac_plan_012_phase_order_schema_create_and_metadata():
    manifest, catalog, dialect = _build_inputs()

    p = migration_planner.plan(manifest, catalog, dialect)
    steps = list(field(p, "steps"))
    assert len(steps) >= 2

    first = steps[0]
    assert field(first, "kind") == "create_schema"
    assert field(first, "phase") == "create_schema"
    assert field(first, "sql") == "CREATE SCHEMA IF NOT EXISTS wh.core"

    second = steps[1]
    assert field(second, "phase") == "create_table"
    assert field(second, "kind") == "create_table"
    assert field(second, "unique_id") == "entity.shop.wh_items"
    assert field(second, "sql").startswith("CREATE TABLE wh.core.wh_items")

    metadata_orders = [
        s
        for s in steps
        if field(s, "phase") == "metadata"
        and field(s, "unique_id") == "entity.shop.orders"
    ]
    assert [field(s, "sql") for s in metadata_orders] == [
        "COMMENT ON TABLE core.orders IS 'New'",
        "COMMENT ON COLUMN core.orders.id IS 'Key'",
        "GRANT SELECT ON TABLE core.orders TO analyst",
    ]

    for s in steps:
        sql = field(s, "sql")
        is_orders = (
            field(s, "unique_id") in ("entity.shop.orders", "table.core.orders")
            or field(s, "relation_key") == "core.orders"
        )
        if is_orders:
            assert field(s, "kind") not in ("drop_table", "rebuild_table", "create_table")
            assert field(s, "phase") not in ("rebuild", "create_table", "drop")
        assert not sql.startswith("DROP TABLE core.orders")
        assert not sql.startswith("CREATE TABLE core.orders")
        assert "core.orders__dmt_new" not in sql