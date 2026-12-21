# hotdocs-criterion: sha256:8409a1c263a37cfe0f39b0be85c796d01f170ab2c0ec815b2173621957c7a893
"""AC-DCORE-009: integrity_query renders primary key, foreign key, check and
not_null integrity queries for BaseDialect (covers R-DCORE-009)."""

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
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
        if existing_file is None and hasattr(existing, "Node"):
            return existing
    return load_module(str(path), "manifest_types")


def _as_query(result):
    if isinstance(result, (list, tuple)):
        assert len(result) == 1, result
        result = result[0]
    assert isinstance(result, str), result
    return result.strip().rstrip(";").strip()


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
    amount = mt.Column(name="amount", type="decimal(18,2)")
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
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )
    return manifest, orders, amount


def test_ac_dcore_009_integrity_queries():
    manifest, orders, amount = _build()
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    pk = _as_query(
        dialect.integrity_query(orders, "primary_key", field(orders, "primary_key"))
    )
    fk = _as_query(
        dialect.integrity_query(
            orders, "foreign_key", field(orders, "foreign_keys")[0]
        )
    )
    ck = _as_query(
        dialect.integrity_query(orders, "check", field(orders, "checks")[0])
    )
    nn = _as_query(dialect.integrity_query(orders, "not_null", amount))

    for q in (pk, fk, ck, nn):
        parsed = sqlglot.parse_one(q)
        assert parsed is not None, q

    assert "GROUP BY id, line" in pk, pk
    assert "HAVING COUNT(*) > 1" in pk, pk
    assert "IS NULL" in pk, pk

    assert "NOT EXISTS" in fk, fk
    assert "core.customer" in fk, fk

    assert ck == "SELECT * FROM core.orders WHERE NOT (amount >= 0)", ck
    assert nn == "SELECT * FROM core.orders WHERE amount IS NULL", nn