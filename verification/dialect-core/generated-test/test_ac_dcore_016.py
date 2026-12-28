# hotdocs-criterion: sha256:f7b6993213641a6d92bbc903074de1a39b1de1341980fb46537506669f527a20
"""AC-DCORE-016 (covers R-DCORE-010): NOT VALID / VALIDATE CONSTRAINT rendering,
capabilities.not_valid, and meta.unvalidated_constraints in build_catalog."""

import importlib.util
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=False):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, name, columns, primary_key=None, foreign_keys=None, checks=None):
    return {
        "unique_id": unique_id,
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
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _bound_manifest():
    mt = _manifest_types()
    customer = _node(
        "entity.shop.customer",
        "customer",
        [_column("id", "bigint")],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        [
            _column("id", "bigint"),
            _column("customer_id", "bigint"),
            _column("amount", "integer"),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[
            {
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
        ],
        checks=[{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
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


def test_not_valid_and_validate_constraint_rendering():
    manifest = _bound_manifest()
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    orders = field(manifest, "nodes")["entity.shop.orders"]
    fk = field(orders, "foreign_keys")[0]
    ck = field(orders, "checks")[0]
    assert field(fk, "name") == "fk_orders_customer"
    assert field(ck, "name") == "ck_orders_1"

    fk_sql = dialect.add_constraint(orders, "foreign_key", fk, "native", not_valid=True)
    ck_sql = dialect.add_constraint(orders, "check", ck, "native")
    val_sql = dialect.validate_constraint(orders, "foreign_key", "fk_orders_customer")

    assert list(fk_sql) == [
        "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer "
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id) NOT VALID"
    ]
    assert list(ck_sql) == ["ALTER TABLE core.orders ADD CONSTRAINT ck_orders_1 CHECK (amount >= 0)"]
    assert list(val_sql) == ["ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"]

    assert field(dialect.capabilities, "not_valid") is False


def _col_row(table, name, pos):
    return {
        "table_schema": "core",
        "table_name": table,
        "column_name": name,
        "ordinal_position": pos,
        "data_type": "INTEGER",
        "is_nullable": "NO",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }


def test_build_catalog_records_unvalidated_constraints():
    rows = {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": None},
            {"table_schema": "core", "table_name": "customer", "comment": None},
        ],
        "columns": [
            _col_row("orders", "id", 1),
            _col_row("orders", "customer_id", 2),
            _col_row("orders", "amount", 3),
            _col_row("customer", "id", 1),
        ],
        "key_constraints": [
            {
                "table_schema": "core",
                "table_name": "customer",
                "constraint_name": "pk_customer",
                "constraint_type": "PRIMARY KEY",
                "column_name": "id",
                "ordinal_position": 1,
            },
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

    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(rows)
    nodes = field(catalog, "nodes")

    orders = nodes["table.core.orders"]
    customer = nodes["table.core.customer"]

    orders_meta = field(orders, "meta")
    assert list(orders_meta["unvalidated_constraints"]) == ["fk_orders_customer", "ck_orders_2"]

    customer_meta = field(customer, "meta")
    assert "unvalidated_constraints" not in customer_meta