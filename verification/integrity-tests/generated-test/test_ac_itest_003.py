# hotdocs-criterion: sha256:2bc8cdb966a0ccb1e22c8136f1dea736ebd77c88a26e24771f58ccd3a826c452
import importlib.util
import sys
from pathlib import Path

import integrity_tests


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_dialect_core():
    gen = next(p for p in Path(integrity_tests.__file__).resolve().parents if p.name == "gen")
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
    return load_module(str(path), "dialect_core")


class _Connection:
    """Any object with query(sql) -> list of dicts keyed by lower-cased column name."""

    def __init__(self):
        try:
            import duckdb  # noqa: F401
            self._kind = "duckdb"
            self._con = duckdb.connect(":memory:")
            self._exec("CREATE SCHEMA core")
        except ImportError:
            import sqlite3
            self._kind = "sqlite"
            self._con = sqlite3.connect(":memory:")
            self._con.execute("ATTACH DATABASE ':memory:' AS core")
        self._exec("CREATE TABLE core.customer (id INTEGER)")
        self._exec("INSERT INTO core.customer VALUES (1)")
        self._exec("CREATE TABLE core.orders (id INTEGER, customer_id INTEGER)")
        self._exec("INSERT INTO core.orders VALUES (1, 1), (2, 9), (3, 8)")
        if self._kind == "sqlite":
            self._con.commit()

    def _exec(self, sql):
        return self._con.execute(sql)

    def query(self, sql):
        cur = self._con.execute(sql)
        if cur.description is None:
            return []
        cols = [d[0].lower() for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def _make_test(name, kind, constraint, sql):
    return integrity_tests.IntegrityTest(
        name=name,
        unique_id="entity.shop.orders",
        kind=kind,
        constraint=constraint,
        mode="test",
        sql=sql,
    )


def test_run_tests_pass_fail_error():
    dialect_core = _load_dialect_core()
    dialect = dialect_core.BaseDialect()
    connection = _Connection()

    fk_sql = (
        "SELECT customer_id FROM core.orders c WHERE customer_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM core.customer p WHERE p.id = c.customer_id)"
    )
    check_sql = "SELECT * FROM core.orders WHERE NOT (id > 0)"
    broken_sql = "SELECT * FROM core.missing_table_xyz"

    tests = [
        _make_test("foreign_key__orders__fk_orders_customer", "foreign_key",
                   "fk_orders_customer", fk_sql),
        _make_test("check__orders__ck_orders_1", "check", "ck_orders_1", check_sql),
        _make_test("check__orders__ck_broken", "check", "ck_broken", broken_sql),
    ]

    run = integrity_tests.run_tests(tests, connection, dialect, sample_size=1)

    results = field(run, "results")
    assert len(results) == 3
    by_name = {field(r, "name"): r for r in results}

    fk = by_name["foreign_key__orders__fk_orders_customer"]
    assert field(fk, "status") == "fail"
    assert field(fk, "failures") == 2
    sample = field(fk, "sample")
    assert len(sample) == 1
    row = sample[0]
    assert isinstance(row, dict)
    assert row.get("customer_id") in (8, 9)
    assert field(fk, "message") == "2 violating rows"
    assert field(fk, "kind") == "foreign_key"
    assert field(fk, "constraint") == "fk_orders_customer"

    ck = by_name["check__orders__ck_orders_1"]
    assert field(ck, "status") == "pass"
    assert field(ck, "failures") == 0
    assert field(ck, "message") == ""

    broken = by_name["check__orders__ck_broken"]
    assert field(broken, "status") == "error"
    assert field(broken, "failures") == 0
    assert isinstance(field(broken, "message"), str)
    assert field(broken, "message") != ""

    summary = field(run, "summary")
    assert summary == {"pass": 1, "fail": 1, "error": 1}
    assert field(run, "status") == "fail"