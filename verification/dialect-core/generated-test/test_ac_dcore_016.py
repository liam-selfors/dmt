# hotdocs-criterion: sha256:89cdef4e78ca4ea5b7d41609b1bedaabab6ba521d3e9e301433d00aab4cbdfa4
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


def _build_manifest(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="",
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
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(18,2)", nullable=True),
        ],
        primary_key=None,
        foreign_keys=[fk],
        checks=[ck],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return manifest, orders, fk, ck


def test_ac_dcore_016_not_valid_and_validate_rendering():
    mt = _manifest_types()
    manifest, orders, fk, ck = _build_manifest(mt)
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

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
        "columns": [
            {"table_schema": "core", "table_name": "orders", "column_name": "id",
             "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "orders", "column_name": "customer_id",
             "ordinal_position": 2, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "orders", "column_name": "amount",
             "ordinal_position": 3, "data_type": "DECIMAL(18,2)", "is_nullable": "YES",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "customer", "column_name": "id",
             "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
        ],
        "foreign_keys": [
            {"table_schema": "core", "table_name": "orders",
             "constraint_name": "fk_orders_customer", "column_name": "customer_id",
             "ordinal_position": 1, "ref_schema": "core", "ref_table": "customer",
             "ref_column": "id", "on_delete": None, "on_update": None,
             "is_validated": False},
        ],
        "checks": [
            {"table_schema": "core", "table_name": "orders", "constraint_name": "ck_orders_2",
             "check_clause": "amount < 1000000", "is_validated": "NO"},
            {"table_schema": "core", "table_name": "orders", "constraint_name": "ck_orders_1",
             "check_clause": "amount >= 0", "is_validated": True},
            {"table_schema": "core", "table_name": "customer", "constraint_name": "ck_customer_1",
             "check_clause": "id > 0"},
        ],
    }
    catalog = dialect.build_catalog(rows)
    nodes = field(catalog, "nodes")
    orders = nodes["table.core.orders"]
    customer = nodes["table.core.customer"]

    orders_meta = field(orders, "meta")
    assert list(orders_meta["unvalidated_constraints"]) == ["fk_orders_customer", "ck_orders_2"]

    customer_meta = field(customer, "meta")
    assert "unvalidated_constraints" not in customer_meta