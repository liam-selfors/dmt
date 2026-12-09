# hotdocs-criterion: sha256:4368a1fe899a1945d0297a28512e80246065e6cdfff6f99f48cb1e9630e28a4e
"""AC-PG-008: introspection_queries over pg_catalog lists only ordinary tables,
omits dropped columns and omits indexes backing a primary key (R-PG-007)."""

import os
import uuid

import pytest

import dialect_postgres


DSN_ENV_VARS = (
    "DMT_TEST_POSTGRES_DSN",
    "DMT_POSTGRES_DSN",
    "POSTGRES_DSN",
    "PG_DSN",
    "DATABASE_URL",
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dsn():
    for name in DSN_ENV_VARS:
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


def _get(rows_dict, name):
    return rows_dict[name] if isinstance(rows_dict, dict) else getattr(rows_dict, name)


@pytest.fixture
def live_schema():
    dsn = _dsn()
    if not dsn:
        pytest.skip("no live PostgreSQL server configured")
    try:
        conn = _connect(dsn)
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip("cannot connect to PostgreSQL: " + repr(exc))
    schema = "dmt_ac_pg_008_" + uuid.uuid4().hex[:10]
    try:
        _run(conn, "CREATE SCHEMA " + schema)
        _run(
            conn,
            "CREATE TABLE " + schema + ".orders ("
            "order_id integer PRIMARY KEY, "
            "obsolete integer, "
            "customer text)",
        )
        _run(conn, "ALTER TABLE " + schema + ".orders DROP COLUMN obsolete")
        _run(
            conn,
            "CREATE INDEX ix_orders_customer ON " + schema + ".orders (customer)",
        )
        _run(
            conn,
            "CREATE VIEW " + schema + ".orders_v AS "
            "SELECT order_id, customer FROM " + schema + ".orders",
        )
        pk_rows = _run(
            conn,
            "SELECT i.relname AS index_name "
            "FROM pg_catalog.pg_constraint con "
            "JOIN pg_catalog.pg_class i ON i.oid = con.conindid "
            "JOIN pg_catalog.pg_namespace n ON n.oid = con.connamespace "
            "WHERE con.contype = 'p' AND n.nspname = '" + schema + "'",
        )
        assert len(pk_rows) == 1
        pk_index = pk_rows[0]["index_name"]
        yield conn, schema, pk_index
    finally:
        try:
            _run(conn, "DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()


def _ours(rows, schema):
    return [r for r in rows if str(r["table_schema"]).lower() == schema.lower()]


def test_introspection_queries_filters_tables_dropped_columns_and_pk_index(live_schema):
    conn, schema, pk_index = live_schema

    d = dialect_postgres.dialect()
    queries = d.introspection_queries([schema.upper()])

    tables_sql = _get(queries, "tables")
    columns_sql = _get(queries, "columns")
    indexes_sql = _get(queries, "indexes")

    # tables lists only the ordinary table, not the view
    table_rows = _ours(_run(conn, tables_sql), schema)
    table_names = sorted(str(r["table_name"]).lower() for r in table_rows)
    assert table_names == ["orders"]

    # columns omits the dropped column
    column_rows = _ours(_run(conn, columns_sql), schema)
    order_cols = [
        str(r["column_name"])
        for r in column_rows
        if str(r["table_name"]).lower() == "orders"
    ]
    assert sorted(c.lower() for c in order_cols) == ["customer", "order_id"]
    for r in column_rows:
        name = str(r["column_name"]).lower()
        assert name != "obsolete"
        assert "pg.dropped" not in name

    # indexes omits the primary key index (but keeps the ordinary index)
    index_rows = _ours(_run(conn, indexes_sql), schema)
    index_names = {str(r["index_name"]).lower() for r in index_rows}
    assert pk_index.lower() not in index_names
    assert "ix_orders_customer" in index_names