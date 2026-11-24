# hotdocs-criterion: sha256:625c226cd09a37203c1ffff14022096d7fe82859bb70475fb91e74014921821b
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _manifest_types():
    path, module_name = _dependency_path("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _as_query(value):
    if isinstance(value, (list, tuple)):
        assert len(value) == 1, value
        value = value[0]
    assert isinstance(value, str), value
    return value


def test_ac_dcore_009_integrity_queries():
    sqlglot = pytest.importorskip("sqlglot")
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
    amount = mt.Column(name="amount", type="decimal(10,2)", nullable=True)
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
            mt.Column(name="customer_id", type="bigint", nullable=False),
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

    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    pk_q = _as_query(dialect.integrity_query(orders, "primary_key", field(orders, "primary_key")))
    fk_q = _as_query(dialect.integrity_query(orders, "foreign_key", field(orders, "foreign_keys")[0]))
    ck_q = _as_query(dialect.integrity_query(orders, "check", field(orders, "checks")[0]))
    nn_q = _as_query(dialect.integrity_query(orders, "not_null", amount))

    for q in (pk_q, fk_q, ck_q, nn_q):
        parsed = sqlglot.parse_one(q)
        assert parsed is not None, q

    assert "GROUP BY id, line" in pk_q
    assert "HAVING COUNT(*) > 1" in pk_q
    assert "IS NULL" in pk_q

    assert "NOT EXISTS" in fk_q
    assert "core.customer" in fk_q

    assert ck_q == "SELECT * FROM core.orders WHERE NOT (amount >= 0)"
    assert nn_q == "SELECT * FROM core.orders WHERE amount IS NULL"