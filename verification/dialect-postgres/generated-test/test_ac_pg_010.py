# hotdocs-criterion: sha256:ebcf7923775ea8f2203aaf162d94075ec956df411a20448a576a0540459e7ba3
"""AC-PG-010: every statement the PostgreSQL dialect renders parses with
sqlglot (read postgres) and executes on a live server; the foreign key it
renders is enforced natively."""

import copy
import importlib.util
import os
import sys
import uuid
from pathlib import Path

import pytest

import dialect_postgres


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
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
    for name in ("DMT_TEST_POSTGRES_DSN", "DMT_POSTGRES_DSN", "POSTGRES_DSN", "PG_DSN", "DATABASE_URL"):
        if os.environ.get(name):
            dsn = os.environ[name]
            break
    errors = []
    try:
        import psycopg  # noqa: F401

        try:
            conn = psycopg.connect(dsn or "", autocommit=True, connect_timeout=5)
            return conn
        except Exception as exc:  # pragma: no cover - environment dependent
            errors.append(repr(exc))
    except ImportError:
        pass
    try:
        import psycopg2  # noqa: F401

        try:
            conn = psycopg2.connect(dsn or "", connect_timeout=5)
            conn.autocommit = True
            return conn
        except Exception as exc:  # pragma: no cover - environment dependent
            errors.append(repr(exc))
    except ImportError:
        pass
    pytest.skip("no live PostgreSQL server reachable: " + "; ".join(errors or ["no driver installed"]))


def _as_list(result):
    if isinstance(result, str):
        return [result]
    return list(result)


def _node_dict(unique_id, name, schema, description, columns, primary_key,
               unique_keys, foreign_keys, indexes):
    return {
        "unique_id": unique_id,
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


def _column_dict(name, type_text, nullable=True, identity=False, description=""):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": identity,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _is_fk_violation(exc):
    code = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
    if code == "23503":
        return True
    return type(exc).__name__ == "ForeignKeyViolation"


def test_every_rendered_statement_parses_and_executes_on_postgres():
    sqlglot = pytest.importorskip("sqlglot")
    conn = _connect()

    mt = _load_dependency("manifest-types")
    schema = "dmt_ac_pg010_" + uuid.uuid4().hex[:12]

    customer_uid = "entity.shop.customer"
    orders_uid = "entity.shop.orders"
    manifest_dict = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z",
                     "invocation_id": str(uuid.uuid4())},
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            customer_uid: _node_dict(
                customer_uid, "customer", schema, "Customers of the shop",
                [
                    _column_dict("id", "bigint", nullable=False, identity=True),
                    _column_dict("email", "string(320)", nullable=False,
                                 description="Customer's e-mail address"),
                ],
                {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
                [{"name": "uq_customer_email", "columns": ["email"], "enforcement": "auto"}],
                [],
                [],
            ),
            orders_uid: _node_dict(
                orders_uid, "orders", schema, "",
                [
                    _column_dict("id", "bigint", nullable=False),
                    _column_dict("customer_id", "bigint", nullable=False),
                    _column_dict("amount", "decimal(10,2)"),
                ],
                {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
                [],
                [{"name": "fk_orders_customer", "columns": ["customer_id"],
                  "ref_unique_id": customer_uid, "referenced_columns": ["id"],
                  "on_delete": "no_action", "on_update": "no_action",
                  "cardinality": "many_to_one", "optional": False,
                  "enforcement": "auto"}],
                [{"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False}],
            ),
        },
    }
    manifest = mt.manifest_from_dict(manifest_dict)
    nodes = field(manifest, "nodes")
    customer = nodes[customer_uid]
    orders = nodes[orders_uid]

    d = dialect_postgres.dialect()
    bound = d.bind(manifest)
    assert bound is d

    customer_modes = {"pk_customer": "native", "uq_customer_email": "native"}
    orders_modes = {"pk_orders": "native", "fk_orders_customer": "native"}

    email_col = [c for c in field(customer, "columns") if field(c, "name") == "email"][0]

    note_col = mt.Column(name="note", type="string(100)")
    memo_wide = mt.Column(name="memo", type="string(200)")
    memo_not_null = mt.Column(name="memo", type="string(200)", nullable=False)
    memo_default = mt.Column(name="memo", type="string(200)", nullable=False,
                             default="'none'")
    check = mt.Check(name="ck_orders_amount", expression="amount >= 0",
                     enforcement="native")
    index = mt.Index(name="ix_orders_amount", columns=["amount"], unique=False)
    grant = mt.Grant(privilege="select", to=["PUBLIC"])

    orders_renamed = copy.copy(orders)
    setattr(orders_renamed, "name", "orders_v2")

    executed = []
    cur = conn.cursor()

    def run(label, statements):
        statements = _as_list(statements)
        for sql in statements:
            try:
                parsed = sqlglot.parse_one(sql, read="postgres")
            except Exception as exc:
                raise AssertionError(label + ": sqlglot failed to parse " + repr(sql) + ": " + repr(exc))
            assert parsed is not None, label + ": sqlglot parsed nothing from " + repr(sql)
            try:
                cur.execute(sql)
            except Exception as exc:
                raise AssertionError(label + ": execution failed for " + repr(sql) + ": " + repr(exc))
            executed.append((label, sql))
        return statements

    try:
        run("create_schema", d.create_schema(schema))

        ct_customer = run("create_table customer", d.create_table(customer, customer_modes))
        ct_orders = run("create_table orders", d.create_table(orders, orders_modes))
        assert ct_customer and ct_orders
        assert any("FOREIGN KEY" in s.upper() for s in ct_orders)

        run("add_column", d.add_column(orders, note_col))
        run("rename_column", d.rename_column(orders, "note", "memo"))
        run("alter_column_type", d.alter_column_type(orders, memo_wide, old=None))
        run("alter_column_nullable", d.alter_column_nullable(orders, memo_not_null))
        run("alter_column_default", d.alter_column_default(orders, memo_default))
        run("drop_column", d.drop_column(orders, "memo"))
        run("add_constraint", d.add_constraint(orders, "check", check, "native"))
        run("drop_constraint", d.drop_constraint(orders, "check", "ck_orders_amount"))
        run("create_index", d.create_index(orders, index))
        run("drop_index", d.drop_index(orders, "ix_orders_amount"))
        assert run("comment_table", d.comment_table(customer))
        assert run("comment_column", d.comment_column(customer, email_col))
        assert run("grant", d.grant(customer, grant))
        run("rename_table", d.rename_table(orders, "orders_v2"))

        # The foreign key rendered by create_table is enforced natively.
        insert_sql = ("INSERT INTO " + d.relation(orders_renamed)
                      + " (id, customer_id, amount) VALUES (1, 987654321, 1.00)")
        with pytest.raises(Exception) as excinfo:
            cur.execute(insert_sql)
        assert _is_fk_violation(excinfo.value), repr(excinfo.value)

        run("drop_table orders", d.drop_table(orders_renamed))
        run("drop_table customer", d.drop_table(customer))
    finally:
        try:
            cur.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass

    labels = {label.split(" ")[0] for label, _ in executed}
    for required in ("create_table", "add_column", "drop_column", "rename_column",
                     "alter_column_type", "alter_column_nullable", "alter_column_default",
                     "add_constraint", "drop_constraint", "create_index", "drop_index",
                     "comment_table", "comment_column", "grant", "rename_table", "drop_table"):
        assert required in labels, required + " produced no executed statement"