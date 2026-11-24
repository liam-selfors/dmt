# hotdocs-criterion: sha256:b3a24004f420f046f632c516b3b39d0cd75b767888f5792a3ba9c55686d6182f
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
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _single(query):
    if isinstance(query, (list, tuple)):
        assert len(query) == 1, query
        query = query[0]
    assert isinstance(query, str), query
    return query


def _build():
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
    amount = mt.Column(name="amount", type="decimal(18,2)")
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="line", type="integer", nullable=False),
            mt.Column(name="customer_id", type="bigint"),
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
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )
    return manifest, orders, amount


def test_ac_dcore_009_integrity_queries():
    manifest, orders, amount = _build()
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    pk_query = _single(dialect.integrity_query(orders, "primary_key", field(orders, "primary_key")))
    fk_query = _single(dialect.integrity_query(orders, "foreign_key", field(orders, "foreign_keys")[0]))
    ck_query = _single(dialect.integrity_query(orders, "check", field(orders, "checks")[0]))
    nn_query = _single(dialect.integrity_query(orders, "not_null", amount))

    for q in (pk_query, fk_query, ck_query, nn_query):
        assert sqlglot.parse_one(q) is not None, q

    assert "GROUP BY id, line" in pk_query
    assert "HAVING COUNT(*) > 1" in pk_query
    assert "IS NULL" in pk_query

    assert "NOT EXISTS" in fk_query
    assert "core.customer" in fk_query

    assert ck_query == "SELECT * FROM core.orders WHERE NOT (amount >= 0)"
    assert nn_query == "SELECT * FROM core.orders WHERE amount IS NULL"