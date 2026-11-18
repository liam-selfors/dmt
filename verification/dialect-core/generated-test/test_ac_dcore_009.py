# hotdocs-criterion: sha256:26daddbeaf31b09049f9671819994c3af6bd465ce5859c64af1ccb4816884040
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


def _load_manifest_types():
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    candidates = [gen.parent / "gen" / "manifest-types", gen / "manifest-types"]
    for base in candidates:
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), "manifest_types")
        if pkg.is_file():
            return load_module(str(pkg), "manifest_types")
    raise RuntimeError("manifest-types component not found")


def _one(query):
    if isinstance(query, (list, tuple)):
        assert len(query) == 1, query
        query = query[0]
    assert isinstance(query, str), query
    return query


def _build():
    mt = _load_manifest_types()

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

    amount = mt.Column(name="amount", type="decimal(18,2)", nullable=True)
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


def test_ac_dcore_009_integrity_queries():
    manifest, orders, amount = _build()
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    pk_q = _one(dialect.integrity_query(orders, "primary_key", field(orders, "primary_key")))
    fk_q = _one(
        dialect.integrity_query(orders, "foreign_key", field(orders, "foreign_keys")[0])
    )
    ck_q = _one(dialect.integrity_query(orders, "check", field(orders, "checks")[0]))
    nn_q = _one(dialect.integrity_query(orders, "not_null", amount))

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