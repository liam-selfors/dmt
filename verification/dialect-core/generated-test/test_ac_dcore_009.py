# hotdocs-criterion: sha256:11d506441b182ef141be6da1c76152fe7351214147e5ed929b414f4fb9a400db
import importlib.util
import sys
from pathlib import Path

import sqlglot

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(path, "manifest_types")


def _build():
    mt = _manifest_types()
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path="models/customer.yml",
    )
    amount = mt.Column(name="amount", type="decimal(18,2)", nullable=True)
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="line", type="integer", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=True),
            amount,
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id", "line"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
        checks=[mt.Check(name="ck_orders_1", expression="amount >= 0")],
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
    return manifest, orders, amount


def test_integrity_queries_for_each_kind():
    manifest, orders, amount = _build()
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound

    pk_q = dialect.integrity_query(orders, "primary_key", field(orders, "primary_key"))
    fk_q = dialect.integrity_query(orders, "foreign_key", field(orders, "foreign_keys")[0])
    ck_q = dialect.integrity_query(orders, "check", field(orders, "checks")[0])
    nn_q = dialect.integrity_query(orders, "not_null", amount)

    for q in (pk_q, fk_q, ck_q, nn_q):
        assert isinstance(q, str)
        assert sqlglot.parse_one(q) is not None

    assert "GROUP BY id, line" in pk_q
    assert "HAVING COUNT(*) > 1" in pk_q
    assert "IS NULL" in pk_q

    assert "NOT EXISTS" in fk_q
    assert "core.customer" in fk_q

    assert ck_q == "SELECT * FROM core.orders WHERE NOT (amount >= 0)"
    assert nn_q == "SELECT * FROM core.orders WHERE amount IS NULL"