# hotdocs-criterion: sha256:bf50a1dd13f0ceef878aab481f6cd66918551f8f4b9f689d160f2c7b26d100ed
"""AC-PG-008: introspection_queries over a live PostgreSQL server.

Given a live server and a schema containing an ordinary table and a view,
where the table has a dropped column and a primary key, when
introspection_queries for that schema (given in upper case) runs, then
tables lists only the table, columns omits the dropped column, and indexes
omits the primary key index.

The test needs a reachable PostgreSQL server and the psycopg (3) driver.
It is skipped when either is unavailable.
"""

import os
import uuid

import pytest

import dialect_postgres


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dsn_candidates():
    out = []
    for var in ("DMT_TEST_POSTGRES_DSN", "DMT_POSTGRES_DSN", "DMT_PG_DSN",
                "POSTGRES_DSN", "DATABASE_URL"):
        v = os.environ.get(var)
        if v:
            out.append(v)
    # Fall back to libpq environment variables / defaults.
    out.append("")
    return out


def _connect():
    psycopg = pytest.importorskip("psycopg")
    errors = []
    for dsn in _dsn_candidates():
        try:
            return psycopg.connect(dsn, autocommit=True, connect_timeout=5)
        except Exception as exc:  # pragma: no cover - environment dependent
            errors.append(str(exc))
    pytest.skip("no live PostgreSQL server reachable: " + "; ".join(errors)[:500])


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


@pytest.fixture
def live_schema():
    conn = _connect()
    schema = "dmt_ac_pg008_" + uuid.uuid4().hex[:10]
    try:
        _run(conn, "CREATE SCHEMA " + schema)
        _run(conn, "CREATE TABLE " + schema + ".orders ("
                   "order_id integer NOT NULL, "
                   "gone_col integer, "
                   "note text, "
                   "CONSTRAINT pk_orders_ac008 PRIMARY KEY (order_id))")
        _run(conn, "ALTER TABLE " + schema + ".orders DROP COLUMN gone_col")
        _run(conn, "CREATE INDEX ix_orders_note_ac008 ON " + schema + ".orders (note)")
        _run(conn, "CREATE VIEW " + schema + ".orders_view AS "
                   "SELECT order_id, note FROM " + schema + ".orders")
        yield conn, schema
    finally:
        try:
            _run(conn, "DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()


def _rows_for_schema(rows, schema):
    return [r for r in rows if str(r["table_schema"]).lower() == schema.lower()]


def test_introspection_excludes_views_dropped_columns_and_pk_index(live_schema):
    conn, schema = live_schema
    d = dialect_postgres.dialect()
    queries = d.introspection_queries([schema.upper()])

    for name in ("tables", "columns", "indexes"):
        assert name in queries, "missing query " + name

    tables = _rows_for_schema(_run(conn, queries["tables"]), schema)
    columns = _rows_for_schema(_run(conn, queries["columns"]), schema)
    indexes = _rows_for_schema(_run(conn, queries["indexes"]), schema)

    # tables lists only the table (not the view)
    table_names = [str(r["table_name"]).lower() for r in tables]
    assert table_names == ["orders"], table_names

    # columns omits the dropped column
    col_names = [str(r["column_name"]) for r in columns
                 if str(r["table_name"]).lower() == "orders"]
    assert sorted(n.lower() for n in col_names) == ["note", "order_id"], col_names
    assert not any("dropped" in n.lower() or "gone_col" in n.lower() for n in col_names)
    assert not any(str(r["table_name"]).lower() == "orders_view" for r in columns)

    # indexes omits the primary key index
    index_names = [str(r["index_name"]).lower() for r in indexes]
    assert "pk_orders_ac008" not in index_names, index_names