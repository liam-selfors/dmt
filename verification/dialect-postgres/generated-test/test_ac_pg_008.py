# hotdocs-criterion: sha256:0aa7f6d9fafa1a469ae055d199bfec2034efd0fb2d890ae9eb56d8c73580c712
"""AC-PG-008: introspection_queries over pg_catalog lists only ordinary tables,
omits dropped columns, and omits primary key indexes (schemas given in upper case)."""

import os
import uuid

import pytest

import dialect_postgres


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _driver():
    try:
        import psycopg  # type: ignore

        return psycopg
    except Exception:
        return None


def _dsn():
    for name in (
        "DMT_POSTGRES_DSN",
        "DMT_PG_DSN",
        "POSTGRES_DSN",
        "PG_DSN",
        "POSTGRES_URL",
        "DATABASE_URL",
    ):
        value = os.environ.get(name)
        if value:
            return value
    # Fall back to libpq defaults (PGHOST, PGUSER, ...).
    return ""


@pytest.fixture
def conn():
    mod = _driver()
    if mod is None:
        pytest.skip("no PostgreSQL driver (psycopg) installed")
    dsn = _dsn()
    try:
        connection = mod.connect(dsn, autocommit=True, connect_timeout=5)
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip("no live PostgreSQL server reachable: " + repr(exc))
    try:
        yield connection
    finally:
        try:
            connection.close()
        except Exception:
            pass


def _exec(connection, sql):
    cur = connection.cursor()
    try:
        cur.execute(sql)
    finally:
        cur.close()


def _rows(connection, sql):
    cur = connection.cursor()
    try:
        cur.execute(sql)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
    finally:
        cur.close()


@pytest.fixture
def schema(conn):
    name = "dmt_ac_pg_008_" + uuid.uuid4().hex[:10]
    _exec(conn, "CREATE SCHEMA " + name)
    try:
        _exec(
            conn,
            "CREATE TABLE " + name + ".orders ("
            "order_id integer PRIMARY KEY, "
            "obsolete integer, "
            "note text)",
        )
        _exec(conn, "ALTER TABLE " + name + ".orders DROP COLUMN obsolete")
        _exec(
            conn,
            "CREATE VIEW " + name + ".orders_view AS "
            "SELECT order_id, note FROM " + name + ".orders",
        )
        yield name
    finally:
        _exec(conn, "DROP SCHEMA IF EXISTS " + name + " CASCADE")


def test_introspection_lists_table_omits_dropped_column_and_pk_index(conn, schema):
    d = dialect_postgres.dialect()
    queries = d.introspection_queries([schema.upper()])

    for key in ("tables", "columns", "indexes"):
        assert key in queries, "missing query " + repr(key)

    # The name of the index backing the primary key, read from the server.
    pk_rows = _rows(
        conn,
        "SELECT i.relname AS index_name FROM pg_catalog.pg_constraint c "
        "JOIN pg_catalog.pg_class i ON i.oid = c.conindid "
        "JOIN pg_catalog.pg_namespace n ON n.oid = c.connamespace "
        "WHERE c.contype = 'p' AND n.nspname = '" + schema + "'",
    )
    assert len(pk_rows) == 1
    pk_index = pk_rows[0]["index_name"]

    # tables: only the ordinary table, not the view
    table_rows = _rows(conn, queries["tables"])
    mine = [r for r in table_rows if str(r["table_schema"]).lower() == schema]
    assert [str(r["table_name"]).lower() for r in mine] == ["orders"]
    # nothing from any other schema either
    assert all(str(r["table_schema"]).lower() == schema for r in table_rows)

    # columns: the dropped column is absent; the view's columns are absent
    column_rows = _rows(conn, queries["columns"])
    mine_cols = [r for r in column_rows if str(r["table_schema"]).lower() == schema]
    assert all(str(r["table_name"]).lower() == "orders" for r in mine_cols)
    names = [str(r["column_name"]) for r in mine_cols]
    assert sorted(n.lower() for n in names) == ["note", "order_id"]
    assert not any("pg.dropped" in n for n in names)
    assert "obsolete" not in [n.lower() for n in names]

    # indexes: the primary key's index is absent
    index_rows = _rows(conn, queries["indexes"])
    mine_idx = [r for r in index_rows if str(r["table_schema"]).lower() == schema]
    assert pk_index not in [r["index_name"] for r in mine_idx]
    assert mine_idx == []