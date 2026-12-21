# hotdocs-criterion: sha256:959376054a6f88e2fb9c42de1d1168fae5daaa80a929ceb176022266bbb785a6
import importlib.util
import sys
from pathlib import Path

import pytest

import integrity_tests


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_dialect_core():
    gen = next(
        p for p in Path(integrity_tests.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "dialect-core"
    flat = base / "dialect_core.py"
    path = flat if flat.is_file() else base / "dialect_core" / "__init__.py"
    existing = sys.modules.get("dialect_core")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, "dialect_core")


class DuckConnection:
    """Any object with query(sql) -> list of dicts keyed by lower-cased column name."""

    def __init__(self, con):
        self._con = con

    def query(self, sql):
        cur = self._con.execute(sql)
        description = cur.description or []
        cols = [d[0].lower() for d in description]
        rows = cur.fetchall()
        return [dict(zip(cols, row)) for row in rows]


def _make_test(name, unique_id, kind, constraint, mode, sql):
    return integrity_tests.IntegrityTest(
        name=name,
        unique_id=unique_id,
        kind=kind,
        constraint=constraint,
        mode=mode,
        sql=sql,
    )


def test_ac_itest_003_run_tests_pass_fail_error():
    duckdb = pytest.importorskip("duckdb")
    dialect_core = _load_dialect_core()
    dialect = dialect_core.BaseDialect()

    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA core")
    con.execute("CREATE TABLE core.customer (id INTEGER)")
    con.execute("INSERT INTO core.customer VALUES (1)")
    con.execute("CREATE TABLE core.orders (id INTEGER, customer_id INTEGER)")
    con.execute("INSERT INTO core.orders VALUES (1, 1), (2, 9), (3, 8)")
    connection = DuckConnection(con)

    fk_sql = (
        "SELECT customer_id FROM core.orders c WHERE customer_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM core.customer p WHERE p.id = c.customer_id)"
    )
    check_sql = "SELECT * FROM core.orders WHERE NOT (id > 0)"
    broken_sql = "SELECT * FROM core.no_such_table_xyz"

    fk_test = _make_test(
        "foreign_key__orders__fk_orders_customer",
        "entity.shop.orders",
        "foreign_key",
        "fk_orders_customer",
        "test",
        fk_sql,
    )
    check_test = _make_test(
        "check__orders__ck_orders_id",
        "entity.shop.orders",
        "check",
        "ck_orders_id",
        "test",
        check_sql,
    )
    broken_test = _make_test(
        "check__orders__ck_broken",
        "entity.shop.orders",
        "check",
        "ck_broken",
        "test",
        broken_sql,
    )

    run = integrity_tests.run_tests(
        [fk_test, check_test, broken_test], connection, dialect, sample_size=1
    )

    results = field(run, "results")
    assert len(results) == 3
    by_name = {field(r, "name"): r for r in results}

    fk = by_name["foreign_key__orders__fk_orders_customer"]
    assert field(fk, "status") == "fail"
    assert field(fk, "failures") == 2
    sample = field(fk, "sample")
    assert isinstance(sample, list)
    assert len(sample) == 1
    row = sample[0]
    assert isinstance(row, dict)
    assert row.get("customer_id") in (8, 9)
    assert field(fk, "message") == "2 violating rows"

    ck = by_name["check__orders__ck_orders_id"]
    assert field(ck, "status") == "pass"
    assert field(ck, "failures") == 0
    assert field(ck, "message") == ""

    broken = by_name["check__orders__ck_broken"]
    assert field(broken, "status") == "error"
    assert field(broken, "failures") == 0
    assert isinstance(field(broken, "message"), str)
    assert field(broken, "message") != ""

    assert field(run, "summary") == {"pass": 1, "fail": 1, "error": 1}
    assert field(run, "status") == "fail"