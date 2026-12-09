# hotdocs-criterion: sha256:2d2a46692236ca2aac4def7a62a429d3dab55cddf6756c326eded3bf748be4a0
"""AC-DUCK-010: DuckDB introspection_queries read schema s only, report
DuckDB-named PRIMARY KEY / UNIQUE constraints, strip the outer parentheses
of a check expression, and never surface NOT NULL constraints."""

import pytest

import dialect_duckdb

duckdb = pytest.importorskip("duckdb")


QUERY_NAMES = ["tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def run_query(con, sql):
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def lower(v):
    return v.lower() if isinstance(v, str) else v


@pytest.fixture
def setup():
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA s")
    con.execute("CREATE SCHEMA other")
    con.execute(
        "CREATE TABLE s.p ("
        "id BIGINT PRIMARY KEY, "
        "code VARCHAR UNIQUE, "
        "n INTEGER NOT NULL, "
        "CHECK (id > 0))"
    )
    con.execute("CREATE TABLE other.x (a INTEGER NOT NULL, b VARCHAR UNIQUE)")
    d = dialect_duckdb.dialect()
    queries = d.introspection_queries(["S"])
    rows = {}
    for name in QUERY_NAMES:
        assert name in queries, "missing query " + repr(name)
        rows[name] = run_query(con, queries[name])
    yield con, rows
    con.close()


def test_tables_lists_only_p(setup):
    _, rows = setup
    tables = rows["tables"]
    assert [(lower(r["table_schema"]), lower(r["table_name"])) for r in tables] == [("s", "p")]


def test_no_row_from_other_schema(setup):
    _, rows = setup
    for name in QUERY_NAMES:
        for r in rows[name]:
            assert lower(r["table_schema"]) == "s", (name, r)
            assert lower(r["table_name"]) == "p", (name, r)


def test_key_constraints_pk_and_unique_with_duckdb_names(setup):
    con, rows = setup
    keys = rows["key_constraints"]
    pk = [r for r in keys if r["constraint_type"] == "PRIMARY KEY"]
    uq = [r for r in keys if r["constraint_type"] == "UNIQUE"]
    assert len(pk) == 1
    assert len(uq) == 1
    assert len(keys) == 2
    assert lower(pk[0]["column_name"]) == "id"
    assert lower(uq[0]["column_name"]) == "code"
    for r in keys:
        assert isinstance(r["constraint_name"], str) and r["constraint_name"] != ""
    assert pk[0]["constraint_name"] != uq[0]["constraint_name"]

    # Names are the ones DuckDB itself reports, when it exposes them.
    try:
        reported = run_query(
            con,
            "SELECT constraint_name, constraint_type FROM duckdb_constraints() "
            "WHERE lower(schema_name) = 's' AND lower(table_name) = 'p' "
            "AND constraint_type IN ('PRIMARY KEY', 'UNIQUE')",
        )
    except Exception:
        reported = None
    if reported:
        by_type = {r["constraint_type"]: r["constraint_name"] for r in reported}
        assert pk[0]["constraint_name"] == by_type["PRIMARY KEY"]
        assert uq[0]["constraint_name"] == by_type["UNIQUE"]


def test_checks_one_row_without_outer_parentheses(setup):
    _, rows = setup
    checks = rows["checks"]
    assert len(checks) == 1
    assert checks[0]["check_clause"] == "id > 0"
    assert isinstance(checks[0]["constraint_name"], str) and checks[0]["constraint_name"] != ""


def test_no_row_comes_from_not_null(setup):
    _, rows = setup
    for r in rows["key_constraints"]:
        assert r["constraint_type"] in ("PRIMARY KEY", "UNIQUE"), r
        assert lower(r["column_name"]) != "n", r
    for r in rows["checks"]:
        assert "not null" not in str(r["check_clause"]).lower(), r
        assert "not_null" not in str(r["constraint_name"]).lower(), r
    for name in ("key_constraints", "foreign_keys", "checks", "indexes"):
        for r in rows[name]:
            assert "not null" not in " ".join(str(v) for v in r.values()).lower(), (name, r)
            if "column_name" in r:
                assert lower(r["column_name"]) != "n", (name, r)
    assert rows["foreign_keys"] == []