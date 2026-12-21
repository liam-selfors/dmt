# hotdocs-criterion: sha256:e2b26222e96c7fa0b349029e7891b0feed32812223ece22b4ecd98f7c47077ac
"""AC-PG-012: NOT VALID foreign keys and checks are introspected as
unvalidated, and lose that marker once validated (R-PG-007)."""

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
    try:
        import psycopg  # type: ignore

        driver = "psycopg"
    except ImportError:
        try:
            import psycopg2 as psycopg  # type: ignore

            driver = "psycopg2"
        except ImportError:
            pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    dsn = None
    for name in (
        "DMT_TEST_POSTGRES_DSN",
        "DMT_POSTGRES_DSN",
        "DMT_PG_DSN",
        "POSTGRES_DSN",
        "PG_DSN",
        "DATABASE_URL",
    ):
        if os.environ.get(name):
            dsn = os.environ[name]
            break
    if dsn is None:
        dsn = ""
    try:
        conn = psycopg.connect(dsn)
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip("no live PostgreSQL server reachable: " + str(exc))
    conn.autocommit = True
    return conn, driver


def _sqlstate(exc):
    for attr in ("sqlstate", "pgcode"):
        value = getattr(exc, attr, None)
        if value:
            return value
    diag = getattr(exc, "diag", None)
    if diag is not None:
        return getattr(diag, "sqlstate", None)
    return None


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


def _node(nid, name, schema, columns, pk, fks=None, checks=None):
    return {
        "unique_id": nid,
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
        "columns": [
            {
                "name": c,
                "type": t,
                "nullable": c != "id",
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            }
            for c, t in columns
        ],
        "primary_key": {"name": pk, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": fks or [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _introspect(conn, d, schema):
    queries = d.introspection_queries([schema])
    rows = {}
    for qname, sql in queries.items():
        rows[qname] = _query(conn, sql)
    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    matches = [
        n
        for n in nodes.values()
        if str(field(n, "name")).lower() == "orders"
        and str(field(n, "schema")).lower() == schema.lower()
    ]
    assert len(matches) == 1, "expected one orders node in the catalog"
    return matches[0]


def test_ac_pg_012_not_valid_constraints_introspected_then_validated():
    manifest_types = _load_dependency("manifest-types")
    conn, _driver = _connect()
    schema = "dmt_ac_pg_012_" + uuid.uuid4().hex[:10]
    try:
        _execute(conn, "CREATE SCHEMA " + schema)
        _execute(
            conn,
            "CREATE TABLE " + schema + ".customer (id bigint PRIMARY KEY)",
        )
        _execute(
            conn,
            "CREATE TABLE " + schema + ".orders "
            "(id bigint PRIMARY KEY, customer_id bigint, amount integer)",
        )
        _execute(conn, "INSERT INTO " + schema + ".customer (id) VALUES (1)")
        _execute(
            conn,
            "INSERT INTO " + schema + ".orders (id, customer_id, amount) "
            "VALUES (1, 99, -5)",
        )

        fk = {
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
        ck = {"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}
        manifest_dict = {
            "metadata": {
                "dmt_schema_version": 1,
                "dmt_version": "0.1.0a1",
                "generated_at": "2026-11-16T10:00:00Z",
                "invocation_id": "00000000-0000-0000-0000-000000000000",
            },
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "postgres",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {
                "entity.shop.customer": _node(
                    "entity.shop.customer",
                    "customer",
                    schema,
                    [("id", "bigint")],
                    "pk_customer",
                ),
                "entity.shop.orders": _node(
                    "entity.shop.orders",
                    "orders",
                    schema,
                    [("id", "bigint"), ("customer_id", "bigint"), ("amount", "integer")],
                    "pk_orders",
                    fks=[fk],
                    checks=[ck],
                ),
            },
        }
        manifest = manifest_types.manifest_from_dict(manifest_dict)
        orders = field(manifest, "nodes")["entity.shop.orders"]
        fk_obj = field(orders, "foreign_keys")[0]
        ck_obj = field(orders, "checks")[0]

        d = dialect_postgres.dialect()
        assert d.bind(manifest) is d

        # When: add both constraints NOT VALID
        statements = []
        statements += d.add_constraint(
            orders, "foreign_key", fk_obj, "native", not_valid=True
        )
        statements += d.add_constraint(orders, "check", ck_obj, "native", not_valid=True)
        assert statements
        for sql in statements:
            _execute(conn, sql)  # Then: both statements succeed

        node = _introspect(conn, d, schema)
        meta = field(node, "meta") or {}
        assert meta.get("unvalidated_constraints") == [
            "fk_orders_customer",
            "ck_orders_1",
        ]

        # The foreign key is enforced for new rows
        with pytest.raises(Exception) as excinfo:
            _execute(
                conn,
                "INSERT INTO " + schema + ".orders (id, customer_id, amount) "
                "VALUES (2, 98, 1)",
            )
        assert _sqlstate(excinfo.value) == "23503", (
            "expected a foreign key violation, got " + repr(excinfo.value)
        )

        # When: fix the data and validate both inside one transaction
        _execute(conn, "DELETE FROM " + schema + ".orders WHERE id = 1")
        validate = []
        validate += d.validate_constraint(orders, "foreign_key", "fk_orders_customer")
        validate += d.validate_constraint(orders, "check", "ck_orders_1")
        assert validate
        conn.autocommit = False
        try:
            cur = conn.cursor()
            try:
                for sql in validate:
                    cur.execute(sql)
            finally:
                cur.close()
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.autocommit = True

        node = _introspect(conn, d, schema)
        meta = field(node, "meta") or {}
        assert "unvalidated_constraints" not in meta
    finally:
        try:
            try:
                conn.rollback()
            except Exception:
                pass
            conn.autocommit = True
            _execute(conn, "DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()