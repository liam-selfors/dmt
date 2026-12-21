# hotdocs-criterion: sha256:24abee998ad922316f1501a20eb915a00491a63446d7e6c4d18eb53db8e91333
"""AC-PG-008: introspection_queries over pg_catalog lists only ordinary tables,
omits dropped columns, and omits indexes backing a primary key.

Requires a live PostgreSQL server. The connection string is read from the
first set environment variable among DMT_TEST_POSTGRES_DSN, DMT_PG_DSN,
POSTGRES_DSN, PG_DSN and DATABASE_URL; otherwise libpq defaults (PGHOST,
PGUSER, ...) are tried. The test is skipped when no driver is installed or
no server is reachable.
"""

import os
import uuid

import pytest

import dialect_postgres


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


_DSN_VARS = (
    "DMT_TEST_POSTGRES_DSN",
    "DMT_PG_DSN",
    "POSTGRES_DSN",
    "PG_DSN",
    "DATABASE_URL",
)


def _dsn():
    for name in _DSN_VARS:
        value = os.environ.get(name)
        if value:
            return value
    return ""


def _connect():
    dsn = _dsn()
    errors = []
    try:
        import psycopg  # type: ignore

        try:
            conn = psycopg.connect(dsn, autocommit=True, connect_timeout=5)
            return conn
        except Exception as exc:  # pragma: no cover - environment dependent
            errors.append("psycopg: " + repr(exc))
    except ImportError:
        errors.append("psycopg not installed")
    try:
        import psycopg2  # type: ignore

        try:
            conn = psycopg2.connect(dsn, connect_timeout=5)
            conn.autocommit = True
            return conn
        except Exception as exc:  # pragma: no cover - environment dependent
            errors.append("psycopg2: " + repr(exc))
    except ImportError:
        errors.append("psycopg2 not installed")
    pytest.skip("no live PostgreSQL server available: " + "; ".join(errors))


def _execute(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
    finally:
        cur.close()


def _fetch_dicts(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
    finally:
        cur.close()


@pytest.fixture
def pg_schema():
    conn = _connect()
    schema = "dmt_ac_pg_008_" + uuid.uuid4().hex[:10]
    try:
        _execute(conn, "CREATE SCHEMA " + schema)
        _execute(
            conn,
            "CREATE TABLE " + schema + ".t ("
            "id integer NOT NULL, "
            "gone integer, "
            "keep text, "
            "CONSTRAINT pk_t PRIMARY KEY (id))",
        )
        _execute(conn, "ALTER TABLE " + schema + ".t DROP COLUMN gone")
        _execute(
            conn,
            "CREATE VIEW " + schema + ".v AS SELECT id, keep FROM " + schema + ".t",
        )
        yield conn, schema
    finally:
        try:
            _execute(conn, "DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()


def _ours(rows, schema):
    return [
        r for r in rows
        if str(r["table_schema"]).lower() == schema.lower()
    ]


def test_ac_pg_008_introspection_excludes_views_dropped_columns_and_pk_indexes(pg_schema):
    conn, schema = pg_schema

    d = dialect_postgres.dialect()
    queries = d.introspection_queries([schema.upper()])

    assert "tables" in queries
    assert "columns" in queries
    assert "indexes" in queries

    # tables lists only the table (not the view)
    table_rows = _fetch_dicts(conn, queries["tables"])
    ours = _ours(table_rows, schema)
    assert [str(r["table_name"]).lower() for r in ours] == ["t"], table_rows
    for r in table_rows:
        assert str(r["table_name"]).lower() != "v", table_rows

    # columns omits the dropped column
    column_rows = _fetch_dicts(conn, queries["columns"])
    t_cols = [
        r for r in _ours(column_rows, schema)
        if str(r["table_name"]).lower() == "t"
    ]
    names = sorted(str(r["column_name"]).lower() for r in t_cols)
    assert names == ["id", "keep"], column_rows
    for r in column_rows:
        assert "pg.dropped" not in str(r["column_name"]), column_rows
        assert str(r["column_name"]).lower() != "gone", column_rows

    # indexes omits the primary key index
    index_rows = _fetch_dicts(conn, queries["indexes"])
    for r in _ours(index_rows, schema):
        assert str(r["index_name"]).lower() != "pk_t", index_rows
    for r in index_rows:
        assert str(r["index_name"]).lower() != "pk_t", index_rows