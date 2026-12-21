# hotdocs-criterion: sha256:07d97ab3f77d9de4583c7b2c2592b5bf56807049aae73e660f040c408c1077c1
"""AC-DCORE-016: NOT VALID / VALIDATE CONSTRAINT rendering and
meta.unvalidated_constraints in build_catalog (covers R-DCORE-010)."""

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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _manifest_types():
    path = _dependency_path("manifest-types")
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _bound_dialect():
    mt = _manifest_types()
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path="models/customer.yml",
    )
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
    )
    ck = mt.Check(name="ck_orders_1", expression="amount >= 0")
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)"),
        ],
        foreign_keys=[fk],
        checks=[ck],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect
    return dialect, orders, fk, ck


def test_add_constraint_not_valid_and_validate_constraint():
    dialect, orders, fk, ck = _bound_dialect()

    fk_sql = dialect.add_constraint(orders, "foreign_key", fk, "native", not_valid=True)
    ck_sql = dialect.add_constraint(orders, "check", ck, "native")
    validate_sql = dialect.validate_constraint(orders, "foreign_key", "fk_orders_customer")

    assert list(fk_sql) == [
        "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY "
        "(customer_id) REFERENCES core.customer (id) NOT VALID"
    ]
    assert list(ck_sql) == [
        "ALTER TABLE core.orders ADD CONSTRAINT ck_orders_1 CHECK (amount >= 0)"
    ]
    assert list(validate_sql) == [
        "ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"
    ]
    assert field(dialect.capabilities, "not_valid") is False


def _catalog_rows():
    def col(table, name, pos, data_type, nullable):
        return {
            "table_schema": "core",
            "table_name": table,
            "column_name": name,
            "ordinal_position": pos,
            "data_type": data_type,
            "is_nullable": nullable,
            "column_default": None,
            "comment": None,
            "is_identity": "NO",
        }

    return {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": None},
            {"table_schema": "core", "table_name": "customer", "comment": None},
        ],
        "columns": [
            col("orders", "id", 1, "BIGINT", "NO"),
            col("orders", "customer_id", 2, "BIGINT", "NO"),
            col("orders", "amount", 3, "DECIMAL(10,2)", "YES"),
            col("customer", "id", 1, "BIGINT", "NO"),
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
            }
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


def test_build_catalog_records_unvalidated_constraints():
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(_catalog_rows())
    nodes = field(catalog, "nodes")

    orders = nodes["table.core.orders"]
    customer = nodes["table.core.customer"]

    orders_meta = field(orders, "meta")
    assert list(orders_meta["unvalidated_constraints"]) == [
        "fk_orders_customer",
        "ck_orders_2",
    ]

    customer_meta = field(customer, "meta")
    assert "unvalidated_constraints" not in customer_meta