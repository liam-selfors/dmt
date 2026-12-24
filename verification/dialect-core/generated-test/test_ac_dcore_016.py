# hotdocs-criterion: sha256:5089e2380abda428c17421c3c4db525c10c500a1417d129d2f917e9519f16fe6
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
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _build_manifest():
    mt = _manifest_types()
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
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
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


def test_ac_dcore_016_render_not_valid_and_validate():
    manifest, orders, fk, ck = _build_manifest()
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
    assert list(ck_sql) == [
        "ALTER TABLE core.orders ADD CONSTRAINT ck_orders_1 CHECK (amount >= 0)"
    ]
    assert list(val_sql) == [
        "ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"
    ]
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
                "on_delete": None,
                "on_update": None,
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
    assert orders_meta["unvalidated_constraints"] == ["fk_orders_customer", "ck_orders_2"]

    customer_meta = field(nodes["table.core.customer"], "meta")
    assert "unvalidated_constraints" not in customer_meta