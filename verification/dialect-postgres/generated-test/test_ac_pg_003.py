# hotdocs-criterion: sha256:8fc8e6ee77ce530829aab474af1726343645f1f3c94acf9857f86ac1005e6a63
"""AC-PG-003: format_type text read back from pg_catalog normalizes to the
same physical spelling as render_type(t), and maps back to logical type t."""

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
    for name in ("DMT_TEST_POSTGRES_DSN", "VAR_DMT_TEST_POSTGRES_DSN", "VAR-DMT-TEST-POSTGRES-DSN"):
        value = os.environ.get(name)
        if value:
            return value
    return None


def _connect(dsn):
    try:
        import psycopg  # type: ignore
    except ImportError:
        psycopg = None
    if psycopg is not None:
        return psycopg.connect(dsn, autocommit=True)
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _q(name):
    return '"' + name.replace('"', '""') + '"'


@pytest.fixture
def pg_conn():
    dsn = _dsn()
    if not dsn:
        pytest.skip("VAR-DMT-TEST-POSTGRES-DSN (DMT_TEST_POSTGRES_DSN) not set")
    conn = _connect(dsn)
    try:
        yield conn
    finally:
        conn.close()


def test_ac_pg_003_format_type_round_trip(pg_conn):
    d = dialect_postgres.dialect()

    schema = "dmt_ac_pg_003_" + uuid.uuid4().hex[:12]
    table = "types_probe"
    rel = _q(schema) + "." + _q(table)

    columns = []
    for i, t in enumerate(TYPES):
        columns.append(("c" + str(i), t, d.render_type(t)))

    ddl = (
        "CREATE TABLE " + rel + " (\n  "
        + ",\n  ".join(_q(name) + " " + physical for name, _, physical in columns)
        + "\n)"
    )

    cur = pg_conn.cursor()
    try:
        cur.execute("CREATE SCHEMA " + _q(schema))
        try:
            cur.execute(ddl)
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
        finally:
            cur.execute("DROP SCHEMA " + _q(schema) + " CASCADE")
    finally:
        cur.close()

    reported = {row[0]: row[1] for row in rows}
    assert sorted(reported) == sorted(name for name, _, _ in columns)

    failures = []
    for name, t, physical in columns:
        fmt = reported[name]
        got_phys = d.normalize_physical(fmt)
        want_phys = d.normalize_physical(physical)
        if got_phys != want_phys:
            failures.append(
                t + ": normalize_physical(" + repr(fmt) + ") = " + repr(got_phys)
                + " != normalize_physical(" + repr(physical) + ") = " + repr(want_phys)
            )
        try:
            got_logical = d.logical_type(fmt)
        except Exception as exc:  # report, don't abort the sweep
            failures.append(t + ": logical_type(" + repr(fmt) + ") raised " + repr(exc))
            continue
        if got_logical != t:
            failures.append(
                t + ": logical_type(" + repr(fmt) + ") = " + repr(got_logical)
                + " != " + repr(t)
            )

    assert not failures, "\n".join(failures)