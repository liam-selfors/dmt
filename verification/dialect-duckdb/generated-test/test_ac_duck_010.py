# hotdocs-criterion: sha256:ec00c865d8a69e8c46a401280e9657a4181e10750a03f44084b7f97ff6d8b1b5
"""AC-DUCK-010: DuckDB introspection queries (R-DUCK-006)."""

import pytest

import dialect_duckdb

duckdb = pytest.importorskip("duckdb")


QUERY_NAMES = ["tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def run(con, sql):
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def lower(value):
    return value.lower() if isinstance(value, str) else value


@pytest.fixture
def con():
    c = duckdb.connect(":memory:")
    c.execute("CREATE SCHEMA s")
    c.execute("CREATE SCHEMA other")
    c.execute(
        "CREATE TABLE s.p ("
        "id BIGINT PRIMARY KEY, "
        "code VARCHAR UNIQUE, "
        "n VARCHAR NOT NULL, "
        "CHECK (id > 0))"
    )
    c.execute("CREATE TABLE other.x (a INTEGER)")
    yield c
    c.close()


def test_ac_duck_010_introspection_rows(con):
    d = dialect_duckdb.dialect()
    queries = d.introspection_queries(["S"])

    rows = {}
    for name in QUERY_NAMES:
        sql = field(queries, name)
        assert isinstance(sql, str) and sql.strip(), name
        rows[name] = run(con, sql)

    # tables lists only p
    tables = rows["tables"]
    assert [lower(r["table_name"]) for r in tables] == ["p"]
    assert all(lower(r["table_schema"]) == "s" for r in tables)

    # What DuckDB itself reports for s.p
    reported = run(
        con,
        "SELECT constraint_type, constraint_name, expression "
        "FROM duckdb_constraints() "
        "WHERE lower(schema_name) = 's' AND lower(table_name) = 'p'",
    )
    pk_names = {r["constraint_name"] for r in reported if r["constraint_type"] == "PRIMARY KEY"}
    uq_names = {r["constraint_name"] for r in reported if r["constraint_type"] == "UNIQUE"}
    nn_names = {
        r["constraint_name"]
        for r in reported
        if r["constraint_type"] == "NOT NULL" and r["constraint_name"]
    }

    # key_constraints: PRIMARY KEY on id and UNIQUE on code, DuckDB-generated names
    keys = rows["key_constraints"]
    for r in keys:
        assert r["constraint_type"] in ("PRIMARY KEY", "UNIQUE"), r
        assert lower(r["table_schema"]) == "s"
        assert lower(r["table_name"]) == "p"
        assert r["constraint_name"], r
    pk_rows = [r for r in keys if r["constraint_type"] == "PRIMARY KEY"]
    uq_rows = [r for r in keys if r["constraint_type"] == "UNIQUE"]
    assert [lower(r["column_name"]) for r in pk_rows] == ["id"]
    assert [lower(r["column_name"]) for r in uq_rows] == ["code"]
    assert len(keys) == 2
    assert {r["constraint_name"] for r in pk_rows} == pk_names
    assert {r["constraint_name"] for r in uq_rows} == uq_names

    # checks: exactly one row with clause "id > 0"
    checks = rows["checks"]
    assert len(checks) == 1, checks
    assert checks[0]["check_clause"] == "id > 0"
    assert lower(checks[0]["table_schema"]) == "s"
    assert lower(checks[0]["table_name"]) == "p"
    assert checks[0]["constraint_name"] not in nn_names

    # no row anywhere comes from a NOT NULL constraint
    for name, query_rows in rows.items():
        for r in query_rows:
            if "constraint_type" in r:
                assert r["constraint_type"] != "NOT NULL", (name, r)
            if "constraint_name" in r and r["constraint_name"]:
                assert r["constraint_name"] not in nn_names, (name, r)
            if "check_clause" in r and isinstance(r["check_clause"], str):
                assert "NOT NULL" not in r["check_clause"].upper(), (name, r)
            if "index_name" in r and r["index_name"]:
                assert r["index_name"] not in nn_names, (name, r)

    # nothing from schema other leaks into any query
    for name, query_rows in rows.items():
        for r in query_rows:
            if "table_schema" in r:
                assert lower(r["table_schema"]) == "s", (name, r)