# hotdocs-criterion: sha256:af150581517a69aef4349c7f17fba72c2232a968cd1ca1d57e9b8f959800613f
"""AC-DUCK-010: DuckDB introspection queries read key constraints and checks
with DuckDB's own names and never report NOT NULL constraints."""

import duckdb

import dialect_duckdb


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _run(con, sql):
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _setup():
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
    con.execute("CREATE TABLE other.x (a INTEGER)")
    return con


def _all_rows():
    con = _setup()
    d = dialect_duckdb.dialect()
    queries = d.introspection_queries(["S"])
    rows = {}
    for name in ("tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"):
        sql = queries[name] if isinstance(queries, dict) else getattr(queries, name)
        rows[name] = _run(con, sql)
    con.close()
    return rows


def _lower(v):
    return str(v).lower() if v is not None else None


def test_ac_duck_010_introspection_rows():
    rows = _all_rows()

    # tables lists only p
    tables = rows["tables"]
    assert [_lower(field(r, "table_name")) for r in tables] == ["p"]
    assert all(_lower(field(r, "table_schema")) == "s" for r in tables)

    # key_constraints: a PRIMARY KEY on id and a UNIQUE on code
    keys = rows["key_constraints"]
    assert keys, "expected key constraint rows"
    for r in keys:
        assert _lower(field(r, "table_schema")) == "s"
        assert _lower(field(r, "table_name")) == "p"
    pairs = sorted(
        (str(field(r, "constraint_type")).upper(), _lower(field(r, "column_name")))
        for r in keys
    )
    assert pairs == [("PRIMARY KEY", "id"), ("UNIQUE", "code")]
    for r in keys:
        cname = field(r, "constraint_name")
        assert isinstance(cname, str) and cname.strip() != ""

    # checks: exactly one row, clause without outer parentheses
    checks = rows["checks"]
    assert len(checks) == 1
    ck = checks[0]
    assert _lower(field(ck, "table_schema")) == "s"
    assert _lower(field(ck, "table_name")) == "p"
    assert field(ck, "check_clause") == "id > 0"

    # no row anywhere comes from a NOT NULL constraint
    assert rows["foreign_keys"] == []
    for r in keys:
        assert _lower(field(r, "column_name")) != "n"
        assert "NOT NULL" not in str(field(r, "constraint_type")).upper()
    for r in checks:
        assert "NOT NULL" not in str(field(r, "check_clause")).upper()
    for name in ("tables", "key_constraints", "foreign_keys", "checks", "indexes"):
        for r in rows[name]:
            for v in r.values():
                if isinstance(v, str):
                    assert v.strip().upper() != "NOT NULL", (name, r)
    for r in rows["indexes"]:
        assert _lower(field(r, "column_name")) != "n"