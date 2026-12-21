# hotdocs-criterion: sha256:816e2fb7c6882d5bf4e6f655a1ffff66416155dfa8e1d9ad5343fc05621ac292
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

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


def _manifest_types_path():
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve() / "x")
    for start in starts:
        for p in start.parents:
            if p.name == "gen":
                base = p / "manifest-types"
            else:
                base = p / "gen" / "manifest-types"
            flat = base / "manifest_types.py"
            if flat.is_file():
                return flat
            pkg = base / "manifest_types" / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _load_manifest_types():
    path = _manifest_types_path()
    if path is None:
        return None
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except Exception:
            pass
    try:
        return load_module(str(path), "manifest_types")
    except Exception:
        return None


class _Fallback:
    @staticmethod
    def Column(**kw):
        return SimpleNamespace(**kw)

    @staticmethod
    def Node(**kw):
        return SimpleNamespace(**kw)

    @staticmethod
    def KeyConstraint(**kw):
        return SimpleNamespace(**kw)

    @staticmethod
    def ForeignKey(**kw):
        return SimpleNamespace(**kw)

    @staticmethod
    def Check(**kw):
        return SimpleNamespace(**kw)

    @staticmethod
    def Manifest(**kw):
        return SimpleNamespace(**kw)

    @staticmethod
    def new_metadata():
        return {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        }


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


def _node(mt, unique_id, name, columns, primary_key=None, foreign_keys=None, checks=None):
    return mt.Node(
        unique_id=unique_id,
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


def _build(mt):
    customer = _node(
        mt,
        "entity.shop.customer",
        "customer",
        [_column(mt, "id", "bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto"),
    )
    amount = _column(mt, "amount", "decimal(18,2)", nullable=True)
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
    orders = _node(
        mt,
        "entity.shop.orders",
        "orders",
        [
            _column(mt, "id", "bigint", nullable=False),
            _column(mt, "line", "integer", nullable=False),
            _column(mt, "customer_id", "bigint", nullable=False),
            amount,
        ],
        primary_key=pk,
        foreign_keys=[fk],
        checks=[ck],
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )
    return manifest, orders, pk, fk, ck, amount


def _as_sql(result):
    if isinstance(result, (list, tuple)):
        assert len(result) == 1
        result = result[0]
    assert isinstance(result, str)
    return result


def test_ac_dcore_009_integrity_queries():
    sqlglot = pytest.importorskip("sqlglot")
    mt = _load_manifest_types()
    if mt is None:
        mt = _Fallback
    manifest, orders, pk, fk, ck, amount = _build(mt)
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    pk_sql = _as_sql(dialect.integrity_query(orders, "primary_key", pk))
    fk_sql = _as_sql(dialect.integrity_query(orders, "foreign_key", fk))
    ck_sql = _as_sql(dialect.integrity_query(orders, "check", ck))
    nn_sql = _as_sql(dialect.integrity_query(orders, "not_null", amount))

    for sql in (pk_sql, fk_sql, ck_sql, nn_sql):
        parsed = sqlglot.parse_one(sql)
        assert parsed is not None

    assert "GROUP BY id, line" in pk_sql
    assert "HAVING COUNT(*) > 1" in pk_sql
    assert "IS NULL" in pk_sql

    assert "NOT EXISTS" in fk_sql
    assert "core.customer" in fk_sql

    assert ck_sql == "SELECT * FROM core.orders WHERE NOT (amount >= 0)"
    assert nn_sql == "SELECT * FROM core.orders WHERE amount IS NULL"