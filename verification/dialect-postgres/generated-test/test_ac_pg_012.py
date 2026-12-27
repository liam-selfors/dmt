# hotdocs-criterion: sha256:7fee5bfc4a2e62f8e18719e9c23792ac7f88e978677064aed228f0ddaeb359ab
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


def _load_manifest_types():
    gen = next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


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


def _sqlstate(exc):
    code = getattr(exc, "sqlstate", None)
    if code is None:
        code = getattr(exc, "pgcode", None)
    return code


def _execute(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
    finally:
        cur.close()


def _query_rows(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
        if cur.description is None:
            return []
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
    finally:
        cur.close()


def _column(name, type_, nullable):
    return {
        "name": name,
        "type": type_,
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


def _node(unique_id, name, schema, columns, primary_key, foreign_keys, checks):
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
        "foreign_keys": foreign_keys,
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest(mt, schema):
    customer = _node(
        "entity.shop.customer",
        "customer",
        schema,
        [_column("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
        [],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        schema,
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", True),
            _column("amount", "integer", True),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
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
        [{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    data = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return mt.manifest_from_dict(data)


def _introspect(conn, d, schema):
    queries = d.introspection_queries([schema])
    rows = {}
    for name, sql in queries.items():
        rows[name] = _query_rows(conn, sql)
    return d.build_catalog(rows)


def _find_orders(catalog, schema):
    nodes = field(catalog, "nodes")
    values = nodes.values() if isinstance(nodes, dict) else nodes
    found = [
        n
        for n in values
        if str(field(n, "name")).lower() == "orders"
        and str(field(n, "schema")).lower() == schema.lower()
    ]
    assert len(found) == 1, "expected exactly one orders node in the catalog"
    return found[0]


def _meta(node):
    meta = field(node, "meta")
    return meta if meta is not None else {}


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


def test_ac_pg_012_not_valid_constraints_are_reported_then_validated(pg):
    conn, schema = pg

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

    mt = _load_manifest_types()
    manifest = _build_manifest(mt, schema)
    d = dialect_postgres.dialect()
    d.bind(manifest)

    nodes = field(manifest, "nodes")
    orders_node = nodes["entity.shop.orders"]
    fk = field(orders_node, "foreign_keys")[0]
    ck = field(orders_node, "checks")[0]

    # When: add both constraints NOT VALID
    fk_sql = d.add_constraint(orders_node, "foreign_key", fk, "native", not_valid=True)
    ck_sql = d.add_constraint(orders_node, "check", ck, "native", not_valid=True)
    assert fk_sql and ck_sql
    for stmt in list(fk_sql) + list(ck_sql):
        _execute(conn, stmt)  # both statements succeed

    catalog = _introspect(conn, d, schema)
    orders = _find_orders(catalog, schema)
    meta = _meta(orders)
    assert "unvalidated_constraints" in meta
    assert list(meta["unvalidated_constraints"]) == ["fk_orders_customer", "ck_orders_1"]

    # The NOT VALID foreign key still checks new rows
    with pytest.raises(Exception) as excinfo:
        _execute(
            conn,
            "INSERT INTO " + schema + ".orders (id, customer_id, amount) VALUES (2, 98, 1)",
        )
    assert _sqlstate(excinfo.value) == "23503", (
        "expected a foreign key violation, got " + repr(excinfo.value)
    )

    # When: delete the violating row and validate both in one transaction
    _execute(conn, "DELETE FROM " + schema + ".orders WHERE id = 1")
    validate_sql = list(
        d.validate_constraint(orders_node, "foreign_key", "fk_orders_customer")
    ) + list(d.validate_constraint(orders_node, "check", "ck_orders_1"))
    assert validate_sql
    _execute(conn, "BEGIN")
    try:
        for stmt in validate_sql:
            _execute(conn, stmt)
        _execute(conn, "COMMIT")
    except Exception:
        _execute(conn, "ROLLBACK")
        raise

    catalog2 = _introspect(conn, d, schema)
    orders2 = _find_orders(catalog2, schema)
    assert "unvalidated_constraints" not in _meta(orders2)