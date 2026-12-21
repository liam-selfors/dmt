# hotdocs-criterion: sha256:03b625d05fadd1fbc8752b8196bf83fcc7d2a805bf28f94945332e503454433c
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _node_dict(name, foreign_keys, checks, columns):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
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
        "foreign_keys": foreign_keys,
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _column(name, type_text):
    return {
        "name": name,
        "type": type_text,
        "nullable": False,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _build_manifest():
    mt = _manifest_types()
    fk = {
        "name": "fk_orders_customer",
        "columns": ["customer_id"],
        "ref_unique_id": "entity.shop.customer",
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }
    ck = {"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}
    orders = _node_dict(
        "orders",
        [fk],
        [ck],
        [_column("id", "bigint"), _column("customer_id", "bigint"), _column("amount", "decimal(18,2)")],
    )
    customer = _node_dict("customer", [], [], [_column("id", "bigint")])
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": orders,
            "entity.shop.customer": customer,
        },
    }
    return mt.manifest_from_dict(d)


def test_ac_dcore_016_render_not_valid_and_validate():
    manifest = _build_manifest()
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    fk = field(orders, "foreign_keys")[0]
    ck = field(orders, "checks")[0]
    assert field(fk, "name") == "fk_orders_customer"
    assert field(ck, "name") == "ck_orders_1"

    fk_sql = dialect.add_constraint(orders, "foreign_key", fk, "native", not_valid=True)
    ck_sql = dialect.add_constraint(orders, "check", ck, "native")
    val_sql = dialect.validate_constraint(orders, "foreign_key", "fk_orders_customer")

    assert list(fk_sql) == [
        "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) "
        "REFERENCES core.customer (id) NOT VALID"
    ]
    assert list(ck_sql) == ["ALTER TABLE core.orders ADD CONSTRAINT ck_orders_1 CHECK (amount >= 0)"]
    assert list(val_sql) == ["ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"]

    assert field(dialect.capabilities, "not_valid") is False


def test_ac_dcore_016_build_catalog_unvalidated_constraints():
    dialect = dialect_core.BaseDialect()
    rows = {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": None},
            {"table_schema": "core", "table_name": "customer", "comment": None},
        ],
        "foreign_keys": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "fk_orders_customer",
                "column_name": "customer_id",
                "ordinal_position": 1,
                "ref_schema": "core",
                "ref_table": "customer",
                "ref_column": "id",
                "on_delete": "NO ACTION",
                "on_update": "NO ACTION",
                "is_validated": False,
            },
        ],
        "checks": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "ck_orders_2",
                "check_clause": "amount < 1000000",
                "is_validated": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "ck_orders_1",
                "check_clause": "amount >= 0",
                "is_validated": True,
            },
            {
                "table_schema": "core",
                "table_name": "customer",
                "constraint_name": "ck_customer_1",
                "check_clause": "id > 0",
            },
        ],
    }

    catalog = dialect.build_catalog(rows)
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    assert "table.core.customer" in nodes

    orders_meta = field(nodes["table.core.orders"], "meta")
    assert list(orders_meta["unvalidated_constraints"]) == ["fk_orders_customer", "ck_orders_2"]

    customer_meta = field(nodes["table.core.customer"], "meta")
    assert "unvalidated_constraints" not in customer_meta