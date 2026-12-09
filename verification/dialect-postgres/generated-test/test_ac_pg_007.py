# hotdocs-criterion: sha256:c1ff524ddfaf6b6d24ecd323cbfbad867b77591ed1aaa14ea3c03275745b72c2
"""AC-PG-007: a live round trip of create_table/create_index output through
introspection_queries and build_catalog reproduces the deployed nodes."""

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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _dsn():
    for name in (
        "DMT_TEST_POSTGRES_DSN",
        "DMT_POSTGRES_DSN",
        "POSTGRES_DSN",
        "PG_DSN",
        "DATABASE_URL",
    ):
        value = os.environ.get(name)
        if value:
            return value
    if os.environ.get("PGHOST") or os.environ.get("PGDATABASE"):
        return ""
    return None


def _connect():
    dsn = _dsn()
    if dsn is None:
        pytest.skip("no live PostgreSQL server configured")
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
        if cur.description is None:
            return []
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
    finally:
        cur.close()


def _node(unique_id, name, schema, description, columns, primary_key,
          unique_keys, foreign_keys, checks, indexes):
    return {
        "unique_id": unique_id, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": schema, "source_name": None,
        "description": description, "subject_area": None, "tags": [],
        "owner": None, "meta": {}, "columns": columns,
        "primary_key": primary_key, "unique_keys": unique_keys,
        "foreign_keys": foreign_keys, "checks": checks, "indexes": indexes,
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _column(name, type_, nullable=True, default=None, identity=False):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": default,
        "identity": identity, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _build_manifest(manifest_types, schema):
    customer = _node(
        "entity.shop.customer", "customer", schema, "Customers",
        [
            _column("id", "bigint", nullable=False, identity=True),
            _column("email", "string(320)", nullable=False),
            _column("status", "string(10)", default="'new'"),
            _column("created_at", "timestamp_tz", default="current_timestamp"),
        ],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "native"},
        [{"name": "uq_customer_email", "columns": ["email"], "enforcement": "native"}],
        [], [], [],
    )
    orders = _node(
        "entity.shop.orders", "orders", schema, "",
        [
            _column("id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("amount", "decimal(10,2)"),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        [],
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["id"], "on_delete": "cascade",
            "on_update": "no_action", "cardinality": "many_to_one",
            "optional": False, "enforcement": "native",
        }],
        [{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "native"}],
        [{"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False}],
    )
    data = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders},
    }
    return manifest_types.manifest_from_dict(data)


def _native_modes(node):
    modes = {}
    pk = field(node, "primary_key")
    if pk is not None:
        modes[field(pk, "name")] = "native"
    for k in field(node, "unique_keys"):
        modes[field(k, "name")] = "native"
    for k in field(node, "foreign_keys"):
        modes[field(k, "name")] = "native"
    for k in field(node, "checks"):
        modes[field(k, "name")] = "native"
    return modes


def test_ac_pg_007_live_catalog_round_trip():
    conn = _connect()
    schema = "dmt_ac_pg_007_" + uuid.uuid4().hex[:10]
    try:
        d = dialect_postgres.dialect()
        manifest_types = _dependency("manifest-types")
        manifest = _build_manifest(manifest_types, schema)
        d.bind(manifest)
        nodes = field(manifest, "nodes")
        customer = nodes["entity.shop.customer"]
        orders = nodes["entity.shop.orders"]

        for sql in d.create_schema(schema):
            _execute(conn, sql)
        for node in (customer, orders):
            for sql in d.create_table(node, _native_modes(node), indexes=False):
                _execute(conn, sql)
            for index in field(node, "indexes"):
                for sql in d.create_index(node, index):
                    _execute(conn, sql)

        queries = d.introspection_queries([schema])
        rows = {name: _query(conn, sql) for name, sql in queries.items()}
        catalog = d.build_catalog(rows)

        cat_nodes = field(catalog, "nodes")
        cust_id = "table." + schema + ".customer"
        ord_id = "table." + schema + ".orders"
        assert cust_id in cat_nodes, sorted(cat_nodes)
        assert ord_id in cat_nodes, sorted(cat_nodes)

        for deployed, cat_id in ((customer, cust_id), (orders, ord_id)):
            actual = cat_nodes[cat_id]
            assert field(actual, "description") == field(deployed, "description")

            exp_cols = field(deployed, "columns")
            act_cols = field(actual, "columns")
            assert [field(c, "name") for c in act_cols] == [
                field(c, "name") for c in exp_cols
            ]
            for e, a in zip(exp_cols, act_cols):
                label = field(e, "name")
                assert field(a, "type") == field(e, "type"), label
                assert bool(field(a, "nullable")) == bool(field(e, "nullable")), label
                assert bool(field(a, "identity")) == bool(field(e, "identity")), label
                assert field(a, "default") == field(e, "default"), label
                assert (field(a, "description") or "") == field(e, "description"), label

            act_pk = field(actual, "primary_key")
            assert act_pk is not None
            assert list(field(act_pk, "columns")) == list(
                field(field(deployed, "primary_key"), "columns")
            )

            assert sorted(
                list(field(k, "columns")) for k in field(actual, "unique_keys")
            ) == sorted(
                list(field(k, "columns")) for k in field(deployed, "unique_keys")
            )

            act_fks = field(actual, "foreign_keys")
            exp_fks = field(deployed, "foreign_keys")
            assert len(act_fks) == len(exp_fks)
            for e, a in zip(exp_fks, act_fks):
                assert list(field(a, "columns")) == list(field(e, "columns"))
                assert field(a, "ref_unique_id") == cust_id
                assert list(field(a, "referenced_columns")) == list(
                    field(e, "referenced_columns")
                )
                assert field(a, "on_delete") == "cascade"
                assert field(a, "on_update") == field(e, "on_update")

            assert sorted(field(c, "name") for c in field(actual, "checks")) == sorted(
                field(c, "name") for c in field(deployed, "checks")
            )

            constraint_names = set(_native_modes(deployed))
            act_index_names = sorted(
                field(i, "name")
                for i in field(actual, "indexes")
                if field(i, "name") not in constraint_names
            )
            assert act_index_names == sorted(
                field(i, "name") for i in field(deployed, "indexes")
            )

        ix = [
            i for i in field(cat_nodes[ord_id], "indexes")
            if field(i, "name") == "ix_orders_customer_id"
        ]
        assert len(ix) == 1
        assert list(field(ix[0], "columns")) == ["customer_id"]
        assert [field(c, "name") for c in field(cat_nodes[ord_id], "checks")] == [
            "ck_orders_1"
        ]
    finally:
        try:
            _execute(conn, 'DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()