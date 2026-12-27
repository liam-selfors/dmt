# hotdocs-criterion: sha256:a20df2b82994eeec19b6606375b9e2742cc06dcd7157f8aa43d6ae3b493b7e76
"""AC-PG-020 (R-PG-014): introspection gives what D21 needs.

Runs against a live PostgreSQL server named by VAR-DMT-TEST-POSTGRES-DSN;
skipped when it is unset.
"""

import os
import uuid

import pytest

import dialect_postgres


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dsn():
    for name in ("DMT_TEST_POSTGRES_DSN", "VAR_DMT_TEST_POSTGRES_DSN",
                 "VAR-DMT-TEST-POSTGRES-DSN"):
        value = os.environ.get(name)
        if value:
            return value
    return None


def _connect(dsn):
    try:
        import psycopg  # type: ignore

        conn = psycopg.connect(dsn, autocommit=True)
        return conn
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _run(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
        if cur.description is None:
            return []
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
    finally:
        cur.close()


def _exec(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
    finally:
        cur.close()


@pytest.fixture
def live():
    dsn = _dsn()
    if not dsn:
        pytest.skip("VAR-DMT-TEST-POSTGRES-DSN is unset")
    conn = _connect(dsn)
    suffix = uuid.uuid4().hex[:10]
    s = "dmt_ac_pg_020_" + suffix
    other = "dmt_ac_pg_020_o_" + suffix
    try:
        _exec(conn, "CREATE SCHEMA " + s)
        _exec(conn, "CREATE SCHEMA " + other)
        _exec(
            conn,
            "CREATE TABLE " + s + ".t ("
            "id integer PRIMARY KEY, "
            "note text, "
            "span int4range, "
            "twice integer GENERATED ALWAYS AS (id * 2) STORED, "
            "CONSTRAINT ck_note CHECK (note <> ''), "
            "CONSTRAINT ck_twice CHECK (twice > id), "
            "CONSTRAINT ex_span EXCLUDE USING gist (span WITH &&))",
        )
        _exec(conn, "CREATE INDEX ix_plain ON " + s + ".t (note)")
        _exec(conn, "CREATE INDEX ix_expr ON " + s + ".t (id, lower(note))")
        _exec(conn, "CREATE INDEX ix_part ON " + s + ".t (id) WHERE note IS NOT NULL")
        _exec(
            conn,
            "CREATE UNIQUE INDEX ux_both ON " + s
            + ".t (lower(note)) WHERE note IS NOT NULL",
        )
        _exec(conn, "CREATE VIEW " + s + ".v AS SELECT id, note FROM " + s + ".t")
        _exec(
            conn,
            "CREATE MATERIALIZED VIEW " + s + ".m AS SELECT id, note FROM " + s + ".t",
        )
        _exec(conn, "CREATE VIEW " + other + ".ov AS SELECT 1 AS one")
        yield conn, s
    finally:
        try:
            _exec(conn, "DROP SCHEMA IF EXISTS " + other + " CASCADE")
            _exec(conn, "DROP SCHEMA IF EXISTS " + s + " CASCADE")
        finally:
            conn.close()


def test_ac_pg_020_introspection_gives_what_d21_needs(live):
    conn, s = live
    d = dialect_postgres.dialect()
    queries = d.introspection_queries([s])

    rows = {}
    for name, sql in queries.items():
        rows[name] = _run(conn, sql)

    # The indexes rows of ix_expr are two: "id" then null.
    ix_expr_rows = [
        r for r in rows["indexes"]
        if str(r["index_name"]) == "ix_expr"
        and str(r["table_schema"]).lower() == s.lower()
    ]
    ix_expr_rows.sort(key=lambda r: int(r["ordinal_position"]))
    assert len(ix_expr_rows) == 2
    assert ix_expr_rows[0]["column_name"] == "id"
    assert ix_expr_rows[1]["column_name"] is None

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    matches = [
        n for n in nodes.values()
        if str(field(n, "name")).lower() == "t"
        and str(field(n, "schema")).lower() == s.lower()
    ]
    assert len(matches) == 1
    t = matches[0]

    # Indexes exactly [ix_plain]; checks ck_note and ck_twice.
    assert [field(i, "name") for i in field(t, "indexes")] == ["ix_plain"]
    assert sorted(field(c, "name") for c in field(t, "checks")) == ["ck_note", "ck_twice"]

    # meta.unmodelled
    meta = field(t, "meta")
    unmodelled = meta["unmodelled"]
    check_entries = [e for e in unmodelled if field(e, "kind") == "check"]
    assert [(field(e, "name"), field(e, "reason")) for e in check_entries] == [
        ("ck_twice", "it uses the column twice, which can't be modelled"),
    ]
    index_entries = [e for e in unmodelled if field(e, "kind") == "index"]
    index_names = [field(e, "name") for e in index_entries]
    assert len(index_names) == len(set(index_names))
    assert {field(e, "name"): field(e, "reason") for e in index_entries} == {
        "ex_span": "an exclusion constraint can't be modelled yet",
        "ix_expr": "an expression or partial index can't be modelled yet",
        "ix_part": "an expression or partial index can't be modelled yet",
        "ux_both": "an expression or partial index can't be modelled yet",
    }

    # platform["views"], beside platform["postgres"]
    platform = field(catalog, "platform")
    assert platform is not None
    assert "postgres" in platform
    views = [
        {"schema": field(v, "schema"), "name": field(v, "name"), "kind": field(v, "kind")}
        for v in platform["views"]
    ]
    assert views == [
        {"schema": s, "name": "m", "kind": "materialized view"},
        {"schema": s, "name": "v", "kind": "view"},
    ]