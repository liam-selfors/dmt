# hotdocs-criterion: sha256:703258e03d201a9388613570d29d9a1a3c3841b518d7df993259c280e8a94578
"""AC-DCORE-009: integrity_query returns the protocol's query for each kind."""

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
    return load_module(str(path), "manifest_types")


def _column(mt, name, type_text, nullable=True):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=nullable,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _node(mt, name, columns, primary_key=None, foreign_keys=None, checks=None):
    return mt.Node(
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
        columns=columns,
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=foreign_keys or [],
        checks=checks or [],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _as_sql(result):
    if isinstance(result, (list, tuple)):
        assert len(result) == 1, result
        result = result[0]
    assert isinstance(result, str), result
    return result


def test_ac_dcore_009_integrity_queries():
    mt = _manifest_types()

    customer = _node(mt, "customer", [_column(mt, "id", "bigint", nullable=False)])

    amount = _column(mt, "amount", "decimal(18,2)")
    orders = _node(
        mt,
        "orders",
        [
            _column(mt, "id", "bigint", nullable=False),
            _column(mt, "line", "integer", nullable=False),
            _column(mt, "customer_id", "bigint"),
            amount,
        ],
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["id", "line"], enforcement="auto"
        ),
        foreign_keys=[
            mt.ForeignKey(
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
        ],
        checks=[
            mt.Check(name="ck_orders_1", expression="amount >= 0", enforcement="auto")
        ],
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

    pk_sql = _as_sql(
        dialect.integrity_query(orders, "primary_key", field(orders, "primary_key"))
    )
    fk_sql = _as_sql(
        dialect.integrity_query(orders, "foreign_key", field(orders, "foreign_keys")[0])
    )
    ck_sql = _as_sql(dialect.integrity_query(orders, "check", field(orders, "checks")[0]))
    nn_sql = _as_sql(dialect.integrity_query(orders, "not_null", amount))

    for sql in (pk_sql, fk_sql, ck_sql, nn_sql):
        parsed = sqlglot.parse_one(sql)
        assert parsed is not None, sql

    assert "GROUP BY id, line" in pk_sql, pk_sql
    assert "HAVING COUNT(*) > 1" in pk_sql, pk_sql
    assert "IS NULL" in pk_sql, pk_sql

    assert "NOT EXISTS" in fk_sql, fk_sql
    assert "core.customer" in fk_sql, fk_sql

    assert ck_sql == "SELECT * FROM core.orders WHERE NOT (amount >= 0)"
    assert nn_sql == "SELECT * FROM core.orders WHERE amount IS NULL"