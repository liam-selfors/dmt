# hotdocs-criterion: sha256:040f1107a8b8e5979fbf4799d7191bbc2eb6788c30f78332120106f9d8f74057
import importlib.util
import os
import sqlite3
import sys
from pathlib import Path

import constraint_fixtures


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(constraint_fixtures.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


class SqliteConnection:
    """A stand-in for a connectors Connection, backed by sqlite3."""

    adapter_type = "duckdb"

    def __init__(self):
        self.conn = sqlite3.connect(":memory:", isolation_level=None)

    def execute(self, sql, params=None):
        cur = self.conn.cursor()
        if params is None:
            cur.execute(sql)
        else:
            cur.execute(sql, tuple(params))
        return None

    def query(self, sql, params=None):
        cur = self.conn.cursor()
        if params is None:
            cur.execute(sql)
        else:
            cur.execute(sql, tuple(params))
        names = [d[0].lower() for d in (cur.description or [])]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def begin(self):
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN")

    def rollback(self):
        if self.conn.in_transaction:
            self.conn.execute("ROLLBACK")

    def commit(self):
        if self.conn.in_transaction:
            self.conn.execute("COMMIT")

    def close(self):
        self.conn.close()


def _column(name, type_text):
    return {"name": name, "type": type_text, "nullable": True, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _node(name, columns, primary_key, unique_keys, foreign_keys, checks):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
            "name": name, "database": None, "schema": "main", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns, "primary_key": primary_key, "unique_keys": unique_keys,
            "foreign_keys": foreign_keys, "checks": checks, "indexes": [], "physical": {},
            "grants": [], "renamed_from": None,
            "original_file_path": "models/" + name + ".yml"}


def _manifest_dict():
    customers = _node(
        "customers",
        [_column("id", "integer"), _column("email", "string")],
        {"name": "pk_customers", "columns": ["id"], "enforcement": "native"},
        [{"name": "uq_customers_email", "columns": ["email"], "enforcement": "native"}],
        [],
        [{"name": "ck_customers_email", "expression": "length(email) >= 3",
          "enforcement": "native"}],
    )
    orders = _node(
        "orders",
        [_column("id", "integer"), _column("customer_id", "integer"),
         _column("amount", "integer")],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        [],
        [{"name": "fk_orders_customer", "columns": ["customer_id"],
          "ref_unique_id": "entity.shop.customers", "referenced_columns": ["id"],
          "on_delete": "no_action", "on_update": "no_action",
          "cardinality": "many_to_one", "optional": False, "enforcement": "test"}],
        [{"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "test"}],
    )
    return {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customers": customers, "entity.shop.orders": orders},
    }


MODES = {
    "entity.shop.customers": {"pk_customers": "native", "uq_customers_email": "native",
                              "ck_customers_email": "native"},
    "entity.shop.orders": {"pk_orders": "native", "fk_orders_customer": "test",
                           "ck_orders_amount": "test"},
}


FIXTURE_YAML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    description: A valid customer\n"
    "    insert:\n"
    "      customers:\n"
    "        - {id: 1, email: 'a@example.com'}\n"
    "    expect: accepted\n"
    "  - name: orphan_order\n"
    "    description: An order whose customer does not exist\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99, amount: 5}\n"
    "    expect: caught\n"
    "    constraint: fk_orders_customer\n"
    "  - name: negative_amount\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 2, customer_id: 1, amount: -5}\n"
    "    expect: caught\n"
    "    constraint: ck_orders_amount\n"
    "  - name: short_email\n"
    "    insert:\n"
    "      customers:\n"
    "        - {id: 2, email: 'ab'}\n"
    "    expect: rejected\n"
    "    constraint: ck_customers_email\n"
    "  - name: email_twice\n"
    "    insert:\n"
    "      customers:\n"
    "        - {id: 3, email: 'x@example.com'}\n"
    "        - {id: 4, email: 'x@example.com'}\n"
    "    expect: rejected\n"
    "    constraint: uq_customers_email\n"
    "  - name: good_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 3, customer_id: 1, amount: 10}\n"
    "    expect: accepted\n"
)


def _build_database():
    c = SqliteConnection()
    c.execute(
        "CREATE TABLE main.customers ("
        "id INTEGER, email VARCHAR, "
        "CONSTRAINT pk_customers PRIMARY KEY (id), "
        "CONSTRAINT uq_customers_email UNIQUE (email), "
        "CONSTRAINT ck_customers_email CHECK (length(email) >= 3))"
    )
    c.execute(
        "CREATE TABLE main.orders ("
        "id INTEGER, customer_id INTEGER, amount INTEGER, "
        "CONSTRAINT pk_orders PRIMARY KEY (id))"
    )
    # Committed order that already violates fk_orders_customer.
    c.execute("INSERT INTO main.orders (id, customer_id, amount) VALUES (?, ?, ?)", [50, 77, 1])
    return c


def test_ac_fix_007_outcomes(tmp_path):
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict(_manifest_dict())

    project_dir = tmp_path / "project"
    (project_dir / "fixtures").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "fixtures" / "billing.yml").write_text(FIXTURE_YAML)

    fixtures = constraint_fixtures.load_fixtures(str(project_dir), ["fixtures"], manifest)

    connection = _build_database()
    dialect = dialect_core.BaseDialect(quoting=False)

    run = constraint_fixtures.run_fixtures(fixtures, manifest, MODES, connection, dialect)

    results = {field(r, "name"): r for r in field(run, "results")}
    for name in ("one_customer", "orphan_order", "negative_amount",
                 "short_email", "email_twice", "good_order"):
        assert name in results, name

    one = results["one_customer"]
    assert field(one, "outcome") == "accepted"
    assert list(field(one, "caught_by")) == []

    orphan = results["orphan_order"]
    assert field(orphan, "outcome") == "caught"
    assert list(field(orphan, "caught_by")) == ["foreign_key__orders__fk_orders_customer"]

    neg = results["negative_amount"]
    assert field(neg, "outcome") == "caught"
    neg_by = list(field(neg, "caught_by"))
    assert len(neg_by) == 1
    assert "ck_orders_amount" in neg_by[0]

    assert field(results["short_email"], "outcome") == "rejected"
    assert field(results["email_twice"], "outcome") == "rejected"
    assert field(results["good_order"], "outcome") == "accepted"

    # The committed violating order is still there afterwards.
    rows = connection.query("SELECT id, customer_id, amount FROM main.orders WHERE id = 50")
    assert rows == [{"id": 50, "customer_id": 77, "amount": 1}]