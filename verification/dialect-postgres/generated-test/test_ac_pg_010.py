# hotdocs-criterion: sha256:0a36b4072476f356272725767eeec33db1405770edf734f17589effa8f110074
"""AC-PG-010: every statement the postgres dialect renders parses with sqlglot
(read postgres) and executes on a live server; the foreign key it renders is
enforced natively."""

import copy
import importlib.util
import os
import sys
import uuid
from pathlib import Path

import pytest

import dialect_postgres


DSN_ENV_VARS = (
    "DMT_TEST_POSTGRES_DSN",
    "DMT_POSTGRES_DSN",
    "POSTGRES_DSN",
    "PG_DSN",
    "DATABASE_URL",
)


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
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _dsn():
    for name in DSN_ENV_VARS:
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
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _sqlstate(exc):
    for attr in ("sqlstate", "pgcode"):
        code = getattr(exc, attr, None)
        if code:
            return code
    diag = getattr(exc, "diag", None)
    if diag is not None:
        code = getattr(diag, "sqlstate", None)
        if code:
            return code
    return None


def _node_dict(uid, name, schema, columns, primary_key, unique_keys,
               foreign_keys, indexes, description):
    return {
        "unique_id": uid,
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
        "checks": [],
        "indexes": indexes,
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _column(name, type_text, nullable=True, identity=False, description="",
            default=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _with_name(node, new_name):
    clone = copy.deepcopy(node)
    if isinstance(clone, dict):
        clone["name"] = new_name
    else:
        clone.name = new_name
    return clone


def _find(items, name):
    for item in items:
        if field(item, "name") == name:
            return item
    raise AssertionError("no item named " + repr(name))


def test_every_rendered_statement_parses_and_executes_and_fk_is_enforced():
    sqlglot = pytest.importorskip("sqlglot")
    dsn = _dsn()
    if not dsn:
        pytest.skip("no live PostgreSQL server configured (" + ", ".join(DSN_ENV_VARS) + ")")

    mt = _manifest_types()
    schema = "dmt_ac_pg_010_" + uuid.uuid4().hex[:12]

    customer = _node_dict(
        "entity.shop.customer", "customer", schema,
        [
            _column("id", "bigint", nullable=False, identity=True,
                    description="Surrogate key"),
            _column("email", "string(320)", nullable=False,
                    description="Contact email"),
        ],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [{"name": "uq_customer_email", "columns": ["email"], "enforcement": "auto"}],
        [],
        [],
        "Customers",
    )
    orders = _node_dict(
        "entity.shop.orders", "orders", schema,
        [
            _column("id", "bigint", nullable=False, description="Order id"),
            _column("customer_id", "bigint", nullable=False,
                    description="Ordering customer"),
            _column("amount", "decimal(10,2)", description="Order amount"),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [],
        [{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        [{"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False}],
        "Orders",
    )
    manifest = mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    })
    nodes = field(manifest, "nodes")
    customer_node = nodes["entity.shop.customer"]
    orders_node = nodes["entity.shop.orders"]

    d = dialect_postgres.dialect()
    bound = d.bind(manifest)
    assert bound is d

    customer_modes = {"pk_customer": "native", "uq_customer_email": "native"}
    orders_modes = {"pk_orders": "native", "fk_orders_customer": "native"}

    note = mt.Column(name="note", type="string(50)")
    note_wide = mt.Column(name="note", type="string(100)")
    note_not_null = mt.Column(name="note", type="string(100)", nullable=False)
    amount_cols = field(orders_node, "columns")
    amount_with_default = copy.deepcopy(_find(amount_cols, "amount"))
    if isinstance(amount_with_default, dict):
        amount_with_default["default"] = "0"
    else:
        amount_with_default.default = "0"
    customer_id_col = _find(amount_cols, "customer_id")
    fk = _find(field(orders_node, "foreign_keys"), "fk_orders_customer")
    ix = _find(field(orders_node, "indexes"), "ix_orders_customer_id")
    grant = mt.Grant(privilege="select", to=["PUBLIC"])
    orders_tmp_node = _with_name(orders_node, "orders_tmp")

    statements = []
    statements += d.create_table(customer_node, customer_modes)
    statements += d.create_table(orders_node, orders_modes)
    statements += d.add_column(orders_node, note)
    statements += d.alter_column_type(orders_node, note_wide, old=note)
    statements += d.alter_column_nullable(orders_node, note_not_null)
    statements += d.alter_column_default(orders_node, amount_with_default)
    statements += d.rename_column(orders_node, "note", "memo")
    statements += d.drop_column(orders_node, "memo")
    statements += d.drop_constraint(orders_node, "foreign_key", "fk_orders_customer")
    statements += d.add_constraint(orders_node, "foreign_key", fk, "native")
    statements += d.drop_index(orders_node, "ix_orders_customer_id")
    statements += d.create_index(orders_node, ix)
    statements += d.comment_table(orders_node)
    statements += d.comment_column(orders_node, customer_id_col)
    statements += d.grant(orders_node, grant)
    statements += d.rename_table(orders_node, "orders_tmp")
    statements += d.rename_table(orders_tmp_node, "orders")

    drop_statements = []
    drop_statements += d.drop_table(orders_node)
    drop_statements += d.drop_table(customer_node)

    all_statements = statements + drop_statements
    assert all_statements, "dialect rendered no statements"
    for sql in all_statements:
        assert isinstance(sql, str) and sql.strip()
        try:
            sqlglot.parse_one(sql, read="postgres")
        except Exception as exc:  # noqa: BLE001
            pytest.fail("sqlglot failed to parse " + repr(sql) + ": " + repr(exc))

    conn = _connect(dsn)
    try:
        cur = conn.cursor()
        cur.execute("CREATE SCHEMA " + schema)
        try:
            for sql in statements:
                try:
                    cur.execute(sql)
                except Exception as exc:  # noqa: BLE001
                    pytest.fail("server rejected " + repr(sql) + ": " + repr(exc))

            fk_error = None
            try:
                cur.execute(
                    "INSERT INTO " + schema + ".orders (id, customer_id) "
                    "VALUES (1, 987654321)"
                )
            except Exception as exc:  # noqa: BLE001
                fk_error = exc
            assert fk_error is not None, "insert with unknown customer_id succeeded"
            code = _sqlstate(fk_error)
            if code is not None:
                assert code == "23503", "expected foreign_key_violation, got " + repr(code)
            else:
                assert "foreign key" in str(fk_error).lower()

            for sql in drop_statements:
                try:
                    cur.execute(sql)
                except Exception as exc:  # noqa: BLE001
                    pytest.fail("server rejected " + repr(sql) + ": " + repr(exc))
        finally:
            try:
                cur.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
            except Exception:  # noqa: BLE001
                pass
    finally:
        conn.close()