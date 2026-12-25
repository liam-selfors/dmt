# hotdocs-criterion: sha256:e12c5fb4262bd8e9fbd6ba5cdd76acb466e396321625de70614e95bb93f1bc52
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node(mt, name, **kw):
    args = dict(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )
    args.update(kw)
    return mt.Node(**args)


def _build():
    mt = _manifest_types()
    customer = _node(
        mt,
        "customer",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto"),
    )
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
        on_delete="no_action",
        on_update="no_action",
        cardinality="many_to_one",
        optional=False,
        enforcement="auto",
    )
    ck = mt.Check(name="ck_orders_1", expression="amount >= 0", enforcement="auto")
    orders = _node(
        mt,
        "orders",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(18,2)", nullable=True),
        ],
        foreign_keys=[fk],
        checks=[ck],
    )
    manifest = mt.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "x",
        },
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )
    return manifest, orders, fk, ck


def test_not_valid_rendering_and_capability():
    manifest, orders, fk, ck = _build()
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    fk_sql = dialect.add_constraint(orders, "foreign_key", fk, "native", not_valid=True)
    ck_sql = dialect.add_constraint(orders, "check", ck, "native")
    val_sql = dialect.validate_constraint(orders, "foreign_key", "fk_orders_customer")

    assert list(fk_sql) == [
        "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY "
        "(customer_id) REFERENCES core.customer (id) NOT VALID"
    ]
    assert list(ck_sql) == ["ALTER TABLE core.orders ADD CONSTRAINT ck_orders_1 CHECK (amount >= 0)"]
    assert list(val_sql) == ["ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"]
    assert field(dialect.capabilities, "not_valid") is False


def test_build_catalog_records_unvalidated_constraints():
    rows = {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": None},
            {"table_schema": "core", "table_name": "customer", "comment": None},
        ],
        "columns": [
            {"table_schema": "core", "table_name": "orders", "column_name": "id",
             "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "orders", "column_name": "customer_id",
             "ordinal_position": 2, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "orders", "column_name": "amount",
             "ordinal_position": 3, "data_type": "INTEGER", "is_nullable": "YES",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "customer", "column_name": "id",
             "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
        ],
        "foreign_keys": [
            {"table_schema": "core", "table_name": "orders",
             "constraint_name": "fk_orders_customer", "column_name": "customer_id",
             "ordinal_position": 1, "ref_schema": "core", "ref_table": "customer",
             "ref_column": "id", "on_delete": "NO ACTION", "on_update": "NO ACTION",
             "is_validated": False},
        ],
        "checks": [
            {"table_schema": "core", "table_name": "orders", "constraint_name": "ck_orders_2",
             "check_clause": "amount < 1000", "is_validated": "NO"},
            {"table_schema": "core", "table_name": "orders", "constraint_name": "ck_orders_1",
             "check_clause": "amount >= 0", "is_validated": True},
            {"table_schema": "core", "table_name": "customer", "constraint_name": "ck_customer_1",
             "check_clause": "id > 0"},
        ],
    }
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(rows)
    nodes = field(catalog, "nodes")
    orders = nodes["table.core.orders"]
    customer = nodes["table.core.customer"]
    orders_meta = field(orders, "meta")
    customer_meta = field(customer, "meta")
    assert list(orders_meta["unvalidated_constraints"]) == ["fk_orders_customer", "ck_orders_2"]
    assert "unvalidated_constraints" not in customer_meta