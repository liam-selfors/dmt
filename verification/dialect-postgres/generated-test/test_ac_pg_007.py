# hotdocs-criterion: sha256:ad43f33bad1393b49793c6c01c330a6ce1921654dd319037bb32c84074fe33c8
"""AC-PG-007 (covers R-PG-009): create_table/create_index output deployed on a
live PostgreSQL server round-trips through introspection_queries and
build_catalog."""

import importlib.util
import os
import sys
import uuid
from pathlib import Path

import pytest

import dialect_postgres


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
    gen = next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _connect():
    dsn = None
    for var in ("DMT_TEST_POSTGRES_DSN", "DMT_POSTGRES_DSN", "POSTGRES_DSN", "DATABASE_URL"):
        if os.environ.get(var):
            dsn = os.environ[var]
            break
    if dsn is None and not os.environ.get("PGHOST"):
        pytest.skip("no live PostgreSQL server configured (set DMT_TEST_POSTGRES_DSN or PGHOST)")
    if dsn is None:
        dsn = ""
    try:
        import psycopg  # type: ignore

        try:
            conn = psycopg.connect(dsn, autocommit=True)
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip("cannot connect to PostgreSQL: " + repr(exc))
        return conn
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    try:
        conn = psycopg2.connect(dsn)
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip("cannot connect to PostgreSQL: " + repr(exc))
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


def _column(name, type_text, *, nullable=True, default=None, identity=False):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, schema, description, columns, primary_key, unique_keys,
          foreign_keys, checks, indexes):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys,
        "foreign_keys": foreign_keys,
        "checks": checks,
        "indexes": indexes,
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest_dict(schema):
    customer = _node(
        "customer",
        schema,
        "Customers",
        [
            _column("id", "bigint", nullable=False, identity=True),
            _column("email", "string(320)", nullable=False),
            _column("status", "string(10)", default="'new'"),
            _column("created_at", "timestamp_tz", default="current_timestamp"),
        ],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "native"},
        [{"name": "uq_customer_email", "columns": ["email"], "enforcement": "native"}],
        [],
        [],
        [],
    )
    orders = _node(
        "orders",
        schema,
        "",
        [
            _column("id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("amount", "decimal(10,2)"),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        [],
        [
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["id"],
                "on_delete": "cascade",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "native",
            }
        ],
        [{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "native"}],
        [{"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False}],
    )
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "ac-pg-007",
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


def _find_node(nodes, unique_id):
    for key, value in nodes.items():
        if key.lower() == unique_id.lower():
            return value
    raise AssertionError("catalog lacks " + unique_id + "; has " + repr(sorted(nodes)))


def _key_names_columns(key):
    if key is None:
        return None
    return (field(key, "name").lower(), [c.lower() for c in field(key, "columns")])


def test_ac_pg_007_catalog_round_trip_on_live_server():
    conn = _connect()
    manifest_types = _load_dependency("manifest-types")

    schema = "dmt_ac_pg_007_" + uuid.uuid4().hex[:10]
    manifest = manifest_types.manifest_from_dict(_build_manifest_dict(schema))
    deployed = field(manifest, "nodes")
    customer = deployed["entity.shop.customer"]
    orders = deployed["entity.shop.orders"]

    d = dialect_postgres.dialect()
    bound = d.bind(manifest)
    assert bound is d

    native_modes = {
        "customer": {"pk_customer": "native", "uq_customer_email": "native"},
        "orders": {"pk_orders": "native", "fk_orders_customer": "native",
                   "ck_orders_1": "native"},
    }

    try:
        for stmt in d.create_schema(schema):
            _execute(conn, stmt)
        for node in (customer, orders):
            for stmt in d.create_table(node, native_modes[field(node, "name")], indexes=False):
                _execute(conn, stmt)
            for index in field(node, "indexes"):
                for stmt in d.create_index(node, index):
                    _execute(conn, stmt)

        queries = d.introspection_queries([schema])
        rows = {name: _query(conn, sql) for name, sql in queries.items()}
        catalog = d.build_catalog(rows)
    finally:
        try:
            _execute(conn, "DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()

    nodes = field(catalog, "nodes")
    cat_customer = _find_node(nodes, "table." + schema + ".customer")
    cat_orders = _find_node(nodes, "table." + schema + ".orders")

    for dep, cat in ((customer, cat_customer), (orders, cat_orders)):
        label = field(dep, "name")
        assert field(cat, "name").lower() == label

        # Columns: names, logical types, nullability, identity, defaults, descriptions.
        dep_cols = field(dep, "columns")
        cat_cols = field(cat, "columns")
        assert [field(c, "name").lower() for c in cat_cols] == [
            field(c, "name") for c in dep_cols
        ], label
        for dc, cc in zip(dep_cols, cat_cols):
            where = label + "." + field(dc, "name")
            assert field(cc, "type") == field(dc, "type"), where
            assert bool(field(cc, "nullable")) == bool(field(dc, "nullable")), where
            assert bool(field(cc, "identity")) == bool(field(dc, "identity")), where
            assert field(cc, "default") == field(dc, "default"), where
            assert field(cc, "description") == field(dc, "description"), where

        # Table description.
        assert field(cat, "description") == field(dep, "description"), label

        # Primary and unique keys.
        assert _key_names_columns(field(cat, "primary_key")) == _key_names_columns(
            field(dep, "primary_key")
        ), label
        assert sorted(_key_names_columns(k) for k in field(cat, "unique_keys")) == sorted(
            _key_names_columns(k) for k in field(dep, "unique_keys")
        ), label

        # Checks: names.
        assert sorted(field(k, "name").lower() for k in field(cat, "checks")) == sorted(
            field(k, "name") for k in field(dep, "checks")
        ), label

        # Indexes: names (ignoring indexes that back key constraints).
        key_names = set()
        pk = field(cat, "primary_key")
        if pk is not None:
            key_names.add(field(pk, "name").lower())
        for k in field(cat, "unique_keys"):
            key_names.add(field(k, "name").lower())
        cat_indexes = [
            i for i in field(cat, "indexes") if field(i, "name").lower() not in key_names
        ]
        assert sorted(field(i, "name").lower() for i in cat_indexes) == sorted(
            field(i, "name") for i in field(dep, "indexes")
        ), label
        for di in field(dep, "indexes"):
            ci = next(i for i in cat_indexes if field(i, "name").lower() == field(di, "name"))
            assert [c.lower() for c in field(ci, "columns")] == field(di, "columns")
            assert bool(field(ci, "unique")) == bool(field(di, "unique"))

    # Foreign keys.
    assert field(cat_customer, "foreign_keys") == []
    cat_fks = field(cat_orders, "foreign_keys")
    assert len(cat_fks) == 1
    fk = cat_fks[0]
    assert field(fk, "name").lower() == "fk_orders_customer"
    assert [c.lower() for c in field(fk, "columns")] == ["customer_id"]
    assert field(fk, "ref_unique_id").lower() == ("table." + schema + ".customer").lower()
    assert [c.lower() for c in field(fk, "referenced_columns")] == ["id"]
    assert field(fk, "on_delete") == "cascade"
    assert field(fk, "on_update") == "no_action"