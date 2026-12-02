# hotdocs-criterion: sha256:7bd9e5cd21174c80d4870f34c0ea5b8006605dfaf56fb4efc70e053caf5cdbf0
import importlib.util
import os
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


def _gen_dir():
    return next(
        p for p in Path(integrity_tests.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


class DuckConnection:
    """Any object with query(sql) -> list of dicts keyed by lower-cased column name."""

    def __init__(self, con):
        self._con = con

    def query(self, sql):
        cur = self._con.execute(sql)
        names = [d[0].lower() for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]


def _make_test(name, unique_id, kind, constraint, mode, sql):
    cls = getattr(integrity_tests, "IntegrityTest", None)
    kwargs = {
        "name": name,
        "unique_id": unique_id,
        "kind": kind,
        "constraint": constraint,
        "mode": mode,
        "sql": sql,
    }
    if cls is None:
        return kwargs
    return cls(**kwargs)


def test_ac_itest_003_run_tests_pass_fail_error():
    duckdb = pytest.importorskip("duckdb")

    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA core")
    con.execute("CREATE TABLE core.customer (id INTEGER)")
    con.execute("INSERT INTO core.customer VALUES (1)")
    con.execute("CREATE TABLE core.orders (id INTEGER, customer_id INTEGER)")
    con.execute("INSERT INTO core.orders VALUES (1, 1), (2, 9), (3, 8)")
    connection = DuckConnection(con)

    dialect_core = _load_dependency("dialect-core")
    dialect = dialect_core.BaseDialect()

    fk_sql = (
        "SELECT customer_id FROM core.orders c WHERE customer_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM core.customer p WHERE p.id = c.customer_id)"
    )
    check_sql = "SELECT * FROM core.orders WHERE NOT (id > 0)"
    broken_sql = "SELECT * FROM core.no_such_table_dmt"

    fk_test = _make_test(
        "foreign_key__orders__fk_orders_customer",
        "entity.shop.orders",
        "foreign_key",
        "fk_orders_customer",
        "test",
        fk_sql,
    )
    check_test = _make_test(
        "check__orders__ck_orders_1",
        "entity.shop.orders",
        "check",
        "ck_orders_1",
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
    assert len(sample) == 1
    row = sample[0]
    row_value = row["customer_id"] if isinstance(row, dict) else getattr(row, "customer_id")
    assert row_value in (8, 9)
    assert field(fk, "message") == "2 violating rows"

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