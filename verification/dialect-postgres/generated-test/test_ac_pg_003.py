# hotdocs-criterion: sha256:3da481318f74848a5f10757c7cc3d9ed490541bba70f41c0d80124279bee10f6
"""AC-PG-003: normalize_physical / logical_type round-trip against a live PostgreSQL.

Given a live server at VAR-DMT-TEST-POSTGRES-DSN and a table created with one
column per supported type, when each column's format_type text is read from
pg_catalog, then normalize_physical(format_type) == normalize_physical(render_type(t))
and logical_type(format_type) == t.
"""

import os
import uuid

import pytest

import dialect_postgres


TYPES = [
    "string",
    "string(20)",
    "char(3)",
    "smallint",
    "integer",
    "bigint",
    "decimal(12,4)",
    "float32",
    "float64",
    "boolean",
    "date",
    "time",
    "timestamp",
    "timestamp_tz",
    "binary",
    "json",
    "uuid",
    "array<bigint>",
]


def _dsn():
    for name in (
        "DMT_TEST_POSTGRES_DSN",
        "VAR_DMT_TEST_POSTGRES_DSN",
        "VAR-DMT-TEST-POSTGRES-DSN",
    ):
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

        conn = psycopg2.connect(dsn)
        conn.autocommit = True
        return conn
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")


@pytest.fixture(scope="module")
def observed():
    dsn = _dsn()
    if not dsn:
        pytest.skip("VAR-DMT-TEST-POSTGRES-DSN (DMT_TEST_POSTGRES_DSN) is not set")

    d = dialect_postgres.dialect()
    rendered = {t: d.render_type(t) for t in TYPES}

    schema = "dmt_ac_pg_003_" + uuid.uuid4().hex[:10]
    table = "type_probe"
    column_names = {t: "c" + str(i) for i, t in enumerate(TYPES)}

    conn = _connect(dsn)
    cur = conn.cursor()
    try:
        cur.execute("CREATE SCHEMA " + schema)
        items = [column_names[t] + " " + rendered[t] for t in TYPES]
        cur.execute(
            "CREATE TABLE " + schema + "." + table + " (\n  "
            + ",\n  ".join(items) + "\n)"
        )
        cur.execute(
            "SELECT a.attname, pg_catalog.format_type(a.atttypid, a.atttypmod) "
            "FROM pg_catalog.pg_attribute a "
            "JOIN pg_catalog.pg_class c ON c.oid = a.attrelid "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = %s AND c.relname = %s "
            "AND a.attnum > 0 AND NOT a.attisdropped "
            "ORDER BY a.attnum",
            (schema, table),
        )
        rows = cur.fetchall()
        by_name = {r[0]: r[1] for r in rows}
        formatted = {t: by_name.get(column_names[t]) for t in TYPES}
        yield {"dialect": d, "rendered": rendered, "formatted": formatted}
    finally:
        try:
            cur.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            try:
                cur.close()
            finally:
                conn.close()


@pytest.mark.parametrize("t", TYPES)
def test_normalize_physical_matches_format_type(observed, t):
    d = observed["dialect"]
    fmt = observed["formatted"][t]
    assert fmt is not None, "column for " + repr(t) + " not found in pg_catalog"
    assert d.normalize_physical(fmt) == d.normalize_physical(observed["rendered"][t]), (
        "type " + repr(t) + ": format_type " + repr(fmt)
        + " vs render_type " + repr(observed["rendered"][t])
    )


@pytest.mark.parametrize("t", TYPES)
def test_logical_type_of_format_type_is_original(observed, t):
    d = observed["dialect"]
    fmt = observed["formatted"][t]
    assert fmt is not None, "column for " + repr(t) + " not found in pg_catalog"
    assert d.logical_type(fmt) == t, (
        "type " + repr(t) + ": format_type " + repr(fmt)
        + " gave logical " + repr(d.logical_type(fmt))
    )