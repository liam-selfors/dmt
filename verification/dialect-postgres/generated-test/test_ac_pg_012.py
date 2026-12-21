# hotdocs-criterion: sha256:9b4c29d602aa6f865551b9445f80f0808858615836ce96d447580d1a50836e4f
"""AC-PG-012: NOT VALID constraints are introspected as unvalidated until validated.

Covers R-PG-007.
"""
import importlib.util
import os
import sys
import uuid
from pathlib import Path

import pytest

import dialect_postgres


# ---------------------------------------------------------------- helpers


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(path, module_name)


def _connect():
    candidates = []
    for var in ("DMT_POSTGRES_DSN", "DMT_PG_DSN", "POSTGRES_DSN", "PG_DSN", "DATABASE_URL"):
        if os.environ.get(var):
            candidates.append(os.environ[var])
    candidates.append("")  # libpq defaults / PG* environment variables

    errors = []
    try:
        import psycopg  # type: ignore

        for dsn in candidates:
            try:
                return psycopg.connect(dsn, autocommit=True)
            except Exception as exc:  # pragma: no cover - environment dependent
                errors.append(repr(exc))
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore

        for dsn in candidates:
            try:
                conn = psycopg2.connect(dsn)
                conn.autocommit = True
                return conn
            except Exception as exc:  # pragma: no cover - environment dependent
                errors.append(repr(exc))
    except ImportError:
        pass
    pytest.skip("no live PostgreSQL server reachable: " + "; ".join(errors))


def _sqlstate(exc):
    for attr in ("sqlstate", "pgcode"):
        value = getattr(exc, attr, None)
        if value:
            return value
    diag = getattr(exc, "diag", None)
    if diag is not None:
        return getattr(diag, "sqlstate", None)
    return None


def _execute(conn, sql, params=None):
    cur = conn.cursor()
    try:
        if params is None:
            cur.execute(sql)
        else:
            cur.execute(sql, params)
    finally:
        cur.close()


def _query_rows(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
        names = [d[0] if not hasattr(d, "name") else d.name for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
    finally:
        cur.close()


def _introspect(dialect, conn, schema):
    queries = dialect.introspection_queries([schema])
    rows = {}
    for name, sql in queries.items():
        rows[name] = _query_rows(conn, sql)
    return dialect.build_catalog(rows)


def _orders_node(catalog, schema):
    nodes = field(catalog, "nodes")
    matches = [
        n
        for n in nodes.values()
        if str(field(n, "name")).lower() == "orders"
        and str(field(n, "schema")).lower() == schema.lower()
    ]
    assert len(matches) == 1, "expected exactly one orders node, got " + repr(list(nodes))
    return matches[0]


def _node_dict(name, schema, columns, primary_key, foreign_keys=None, checks=None):
    return {
        "unique_id": "entity.shop." + name,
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


def _manifest_dict(schema):
    customer = _node_dict(
        "customer",
        schema,
        [_column("id", "bigint", nullable=False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node_dict(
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
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "ac-pg-012",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


# ---------------------------------------------------------------- fixtures


@pytest.fixture
def live():
    conn = _connect()
    schema = "dmt_ac_pg_012_" + uuid.uuid4().hex[:10]
    _execute(conn, "CREATE SCHEMA " + schema)
    try:
        yield conn, schema
    finally:
        try:
            _execute(conn, "ROLLBACK")
        except Exception:
            pass
        try:
            _execute(conn, "DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()


# ---------------------------------------------------------------- test


def test_ac_pg_012_not_valid_constraints_introspected_as_unvalidated(live):
    conn, schema = live

    _execute(conn, "CREATE TABLE " + schema + ".customer (id bigint PRIMARY KEY)")
    _execute(
        conn,
        "CREATE TABLE " + schema + ".orders "
        "(id bigint PRIMARY KEY, customer_id bigint, amount integer)",
    )
    _execute(conn, "INSERT INTO " + schema + ".customer (id) VALUES (1)")
    _execute(
        conn,
        "INSERT INTO " + schema + ".orders (id, customer_id, amount) VALUES (1, 99, -5)",
    )

    manifest_types = _dependency("manifest-types")
    manifest = manifest_types.manifest_from_dict(_manifest_dict(schema))

    d = dialect_postgres.dialect()
    bound = d.bind(manifest)
    assert bound is d

    orders = field(manifest, "nodes")["entity.shop.orders"]
    fk = [k for k in field(orders, "foreign_keys") if field(k, "name") == "fk_orders_customer"][0]
    ck = [k for k in field(orders, "checks") if field(k, "name") == "ck_orders_1"][0]

    fk_statements = d.add_constraint(orders, "foreign_key", fk, "native", not_valid=True)
    ck_statements = d.add_constraint(orders, "check", ck, "native", not_valid=True)
    assert fk_statements and ck_statements

    # Both statements succeed despite the violating existing row.
    for sql in list(fk_statements) + list(ck_statements):
        _execute(conn, sql)

    catalog = _introspect(d, conn, schema)
    orders_node = _orders_node(catalog, schema)
    meta = field(orders_node, "meta")
    assert meta.get("unvalidated_constraints") == ["fk_orders_customer", "ck_orders_1"]

    # New rows are checked: a missing customer is a foreign key violation.
    with pytest.raises(Exception) as excinfo:
        _execute(
            conn,
            "INSERT INTO " + schema + ".orders (id, customer_id, amount) VALUES (2, 98, 1)",
        )
    assert _sqlstate(excinfo.value) == "23503", repr(excinfo.value)

    # Fix the data, then validate both constraints in one transaction.
    _execute(conn, "DELETE FROM " + schema + ".orders WHERE id = 1")

    validate_statements = list(
        d.validate_constraint(orders, "foreign_key", "fk_orders_customer")
    ) + list(d.validate_constraint(orders, "check", "ck_orders_1"))
    assert validate_statements

    _execute(conn, "BEGIN")
    try:
        for sql in validate_statements:
            _execute(conn, sql)
    except Exception:
        _execute(conn, "ROLLBACK")
        raise
    _execute(conn, "COMMIT")

    catalog = _introspect(d, conn, schema)
    orders_node = _orders_node(catalog, schema)
    meta = field(orders_node, "meta")
    assert "unvalidated_constraints" not in meta