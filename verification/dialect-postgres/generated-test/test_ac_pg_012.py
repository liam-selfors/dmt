# hotdocs-criterion: sha256:cfa9740545df041d92666df7bd555b10d90d6819d5f9ba517b68f2dc8e9e7d2a
"""AC-PG-012: NOT VALID constraints are reported as unvalidated by
introspection over pg_catalog, and disappear from meta once validated."""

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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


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


def _sqlstate(exc):
    code = getattr(exc, "sqlstate", None)
    if code is None:
        code = getattr(exc, "pgcode", None)
    if code is None:
        diag = getattr(exc, "diag", None)
        if diag is not None:
            code = getattr(diag, "sqlstate", None)
    return code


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


def _column(name, type_text, nullable=True):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, name, schema, columns, primary_key, foreign_keys=None, checks=None):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest(schema):
    manifest_types = _load_dependency("manifest-types")
    customer = _node(
        "entity.shop.customer",
        "customer",
        schema,
        [_column("id", "bigint", nullable=False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        schema,
        [
            _column("id", "bigint", nullable=False),
            _column("customer_id", "bigint"),
            _column("amount", "integer"),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        checks=[{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    data = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return manifest_types.manifest_from_dict(data)


def _introspect(conn, d, schema):
    queries = d.introspection_queries([schema])
    rows = {}
    for name, sql in queries.items():
        rows[name] = _fetch_dicts(conn, sql)
    return d.build_catalog(rows)


def _orders_node(catalog, schema):
    nodes = field(catalog, "nodes")
    for node in nodes.values():
        if (str(field(node, "name")).lower() == "orders"
                and str(field(node, "schema")).lower() == schema.lower()):
            return node
    raise AssertionError("no orders table node in catalog: " + repr(list(nodes.keys())))


@pytest.fixture
def pg():
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    conn = _connect(dsn)
    schema = "dmt_ac_pg_012_" + uuid.uuid4().hex[:12]
    _execute(conn, "CREATE SCHEMA " + schema)
    try:
        yield conn, schema
    finally:
        try:
            _execute(conn, "ROLLBACK")
        except Exception:
            pass
        try:
            _execute(conn, "DROP SCHEMA " + schema + " CASCADE")
        finally:
            conn.close()


def test_ac_pg_012_not_valid_constraints_then_validated(pg):
    conn, schema = pg

    _execute(conn, "CREATE TABLE " + schema + ".customer (id bigint PRIMARY KEY)")
    _execute(
        conn,
        "CREATE TABLE " + schema + ".orders (id bigint PRIMARY KEY, customer_id bigint, amount integer)",
    )
    _execute(conn, "INSERT INTO " + schema + ".customer (id) VALUES (1)")
    _execute(conn, "INSERT INTO " + schema + ".orders (id, customer_id, amount) VALUES (1, 99, -5)")

    manifest = _build_manifest(schema)
    d = dialect_postgres.dialect().bind(manifest)

    orders = field(manifest, "nodes")["entity.shop.orders"]
    fk = field(orders, "foreign_keys")[0]
    ck = field(orders, "checks")[0]

    # When: add both constraints NOT VALID; both statements succeed.
    fk_sql = d.add_constraint(orders, "foreign_key", fk, "native", not_valid=True)
    ck_sql = d.add_constraint(orders, "check", ck, "native", not_valid=True)
    assert fk_sql and ck_sql
    for sql in list(fk_sql) + list(ck_sql):
        _execute(conn, sql)

    catalog = _introspect(conn, d, schema)
    node = _orders_node(catalog, schema)
    meta = field(node, "meta")
    assert meta.get("unvalidated_constraints") == ["fk_orders_customer", "ck_orders_1"]

    # The foreign key is enforced for new rows.
    with pytest.raises(Exception) as excinfo:
        _execute(
            conn,
            "INSERT INTO " + schema + ".orders (id, customer_id, amount) VALUES (2, 98, 1)",
        )
    assert _sqlstate(excinfo.value) == "23503", repr(excinfo.value)

    # When: remove the violating row and validate both inside one transaction.
    _execute(conn, "DELETE FROM " + schema + ".orders WHERE id = 1")
    statements = list(d.validate_constraint(orders, "foreign_key", "fk_orders_customer"))
    statements += list(d.validate_constraint(orders, "check", "ck_orders_1"))
    assert statements
    _execute(conn, "BEGIN")
    try:
        for sql in statements:
            _execute(conn, sql)
        _execute(conn, "COMMIT")
    except Exception:
        _execute(conn, "ROLLBACK")
        raise

    catalog = _introspect(conn, d, schema)
    node = _orders_node(catalog, schema)
    meta = field(node, "meta")
    assert "unvalidated_constraints" not in meta