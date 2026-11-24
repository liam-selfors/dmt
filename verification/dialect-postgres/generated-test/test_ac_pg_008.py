# hotdocs-criterion: sha256:6147603e501d3d832f67675312c32b13ec2d42a2ceb9dc48b983752764b97232
"""AC-PG-008: introspection_queries over pg_catalog on a live server.

Given a live server and a schema containing an ordinary table and a view,
where the table has a dropped column and a primary key,
When introspection_queries for that schema (given in upper case) runs,
Then tables lists only the table, columns omits the dropped column, and
indexes omits the primary key index.

The live server is taken from one of the environment variables
DMT_TEST_POSTGRES_DSN, DMT_POSTGRES_DSN, POSTGRES_DSN or DATABASE_URL, or
from libpq's PG* variables when PGHOST is set; the test is skipped otherwise
or when no PostgreSQL driver (psycopg / psycopg2) is installed.
"""

import os
import uuid

import pytest

import dialect_postgres


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dsn():
    for name in ("DMT_TEST_POSTGRES_DSN", "DMT_POSTGRES_DSN", "POSTGRES_DSN", "DATABASE_URL"):
        val = os.environ.get(name)
        if val:
            return val
    if os.environ.get("PGHOST"):
        return ""
    return None


def _connect():
    dsn = _dsn()
    if dsn is None:
        pytest.skip("no live PostgreSQL server configured")
    try:
        import psycopg  # noqa: F401

        try:
            conn = psycopg.connect(dsn, autocommit=True)
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip("cannot connect to PostgreSQL: " + repr(exc))
        return conn
    except ImportError:
        pass
    try:
        import psycopg2  # noqa: F401
    except ImportError:
        pytest.skip("no PostgreSQL driver installed")
    try:
        conn = psycopg2.connect(dsn)
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip("cannot connect to PostgreSQL: " + repr(exc))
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
def live_schema():
    conn = _connect()
    schema = "dmt_ac_pg_008_" + uuid.uuid4().hex[:10]
    try:
        _exec(conn, "CREATE SCHEMA " + schema)
        _exec(
            conn,
            "CREATE TABLE " + schema + ".orders ("
            "order_id integer PRIMARY KEY, "
            "gone_col integer, "
            "note text)",
        )
        _exec(conn, "ALTER TABLE " + schema + ".orders DROP COLUMN gone_col")
        _exec(conn, "CREATE INDEX ix_orders_note ON " + schema + ".orders (note)")
        _exec(
            conn,
            "CREATE VIEW " + schema + ".orders_v AS SELECT order_id, note FROM "
            + schema + ".orders",
        )
        yield conn, schema
    finally:
        try:
            _exec(conn, "DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()


def test_introspection_excludes_views_dropped_columns_and_pk_index(live_schema):
    conn, schema = live_schema
    d = dialect_postgres.dialect()
    queries = d.introspection_queries([schema.upper()])

    for name in ("tables", "columns", "indexes"):
        assert name in queries, "missing query " + repr(name)

    # tables: only the ordinary table, not the view
    table_rows = _run(conn, queries["tables"])
    table_names = sorted(
        (str(field(r, "table_schema")).lower(), str(field(r, "table_name")).lower())
        for r in table_rows
    )
    assert table_names == [(schema, "orders")], table_names

    # columns: the dropped column is omitted
    column_rows = _run(conn, queries["columns"])
    order_cols = [
        r for r in column_rows
        if str(field(r, "table_schema")).lower() == schema
        and str(field(r, "table_name")).lower() == "orders"
    ]
    col_names = [str(field(r, "column_name")) for r in order_cols]
    for n in col_names:
        assert "pg.dropped" not in n, col_names
    assert "gone_col" not in [n.lower() for n in col_names], col_names
    assert sorted(n.lower() for n in col_names) == ["note", "order_id"], col_names
    for r in column_rows:
        assert str(field(r, "table_name")).lower() != "orders_v", column_rows

    # indexes: the primary key index is omitted; the plain index remains
    index_rows = _run(conn, queries["indexes"])
    index_names = sorted(
        {
            str(field(r, "index_name")).lower()
            for r in index_rows
            if str(field(r, "table_schema")).lower() == schema
        }
    )
    assert "orders_pkey" not in index_names, index_names
    assert index_names == ["ix_orders_note"], index_names