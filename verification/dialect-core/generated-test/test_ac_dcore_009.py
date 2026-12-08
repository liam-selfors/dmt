# hotdocs-criterion: sha256:960b7272e34e34473e66d2cd1353402a6795f68f95caf9ad87e469359284814a
"""AC-DCORE-009: integrity_query for primary_key, foreign_key, check and not_null."""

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
    path = path.resolve()
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "manifest_types")


def _single(query):
    if isinstance(query, (list, tuple)):
        assert len(query) == 1, query
        query = query[0]
    assert isinstance(query, str), query
    return query.strip()


def _build():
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
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["id"], enforcement="auto"
        ),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/customer.yml",
    )

    amount = mt.Column(name="amount", type="decimal(10,2)", nullable=True)
    pk = mt.KeyConstraint(name="pk_orders", columns=["id", "line"], enforcement="auto")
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

    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="line", type="integer", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            amount,
        ],
        primary_key=pk,
        unique_keys=[],
        foreign_keys=[fk],
        checks=[ck],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )
    return manifest, orders, pk, fk, ck, amount


def test_ac_dcore_009_integrity_queries():
    manifest, orders, pk, fk, ck, amount = _build()

    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    pk_q = _single(dialect.integrity_query(orders, "primary_key", pk))
    fk_q = _single(dialect.integrity_query(orders, "foreign_key", fk))
    ck_q = _single(dialect.integrity_query(orders, "check", ck))
    nn_q = _single(dialect.integrity_query(orders, "not_null", amount))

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