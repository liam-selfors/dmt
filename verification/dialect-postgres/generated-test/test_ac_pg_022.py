# hotdocs-criterion: sha256:52af977290a8887360d900dd2c82bfc4dd101f8738c7b552fee3c0311da8d17c
"""AC-PG-022: an enum column can be turned into the text column that a model
with other labels asks for, and it converges (R-PG-010)."""

import importlib.util
import os
import sys
import uuid
from pathlib import Path

import pytest

import dialect_postgres


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _manifest_types():
    path, module_name = _dependency_path("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _connect(dsn):
    try:
        import psycopg  # type: ignore

        return psycopg.connect(dsn, autocommit=True)
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _execute(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
    finally:
        cur.close()


def _query(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
    finally:
        cur.close()


@pytest.fixture
def live():
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    conn = _connect(dsn)
    schema = "dmt_ac_pg_022_" + uuid.uuid4().hex[:10]
    try:
        _execute(conn, "CREATE SCHEMA " + schema)
        _execute(
            conn,
            "CREATE TYPE " + schema + ".order_status AS ENUM ('new', 'paid')",
        )
        _execute(
            conn,
            "CREATE TABLE " + schema + ".t (id integer, status "
            + schema + ".order_status NOT NULL DEFAULT 'new')",
        )
        _execute(conn, "INSERT INTO " + schema + ".t (id, status) VALUES (1, 'paid')")
        yield conn, schema
    finally:
        try:
            _execute(conn, "DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()


def test_ac_pg_022_enum_column_to_text_converges(live):
    conn, schema = live
    mt = _manifest_types()

    new_column = mt.Column(
        name="status",
        type="string",
        nullable=False,
        default="'new'",
        accepted_values=["new", "paid", "refunded"],
    )
    old_column = mt.Column(
        name="status",
        type="string",
        nullable=False,
        default="'new'",
        accepted_values=["new", "paid"],
        meta={"enum_type": schema + ".order_status", "physical_type": schema.upper() + ".ORDER_STATUS"},
    )
    id_column = mt.Column(name="id", type="integer", nullable=True)
    node = mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        schema=schema,
        columns=[id_column, new_column],
    )

    d = dialect_postgres.dialect()
    statements = d.alter_column_type(node, new_column, old=old_column)
    assert isinstance(statements, list)
    assert statements, "alter_column_type rendered no statements"

    try:
        import sqlglot  # type: ignore
    except ImportError:
        sqlglot = None
    for sql in statements:
        if sqlglot is not None:
            sqlglot.parse_one(sql, read="postgres")
        _execute(conn, sql)

    queries = d.introspection_queries([schema])
    rows = {name: _query(conn, sql) for name, sql in queries.items()}
    catalog = d.build_catalog(rows)

    nodes = field(catalog, "nodes")
    table = None
    for n in nodes.values():
        if (
            str(field(n, "name")).lower() == "t"
            and str(field(n, "schema")).lower() == schema.lower()
        ):
            table = n
    assert table is not None, "table t not found in catalog"

    status = None
    for c in field(table, "columns"):
        if str(field(c, "name")).lower() == "status":
            status = c
    assert status is not None, "column status not found in catalog"

    meta = field(status, "meta")
    assert field(meta, "physical_type") == "VARCHAR"
    assert field(status, "type") == "string"
    assert field(status, "accepted_values") is None
    assert field(status, "default") == "'new'"

    data = _query(conn, "SELECT status FROM " + schema + ".t WHERE id = 1")
    assert len(data) == 1
    assert data[0]["status"] == "paid"