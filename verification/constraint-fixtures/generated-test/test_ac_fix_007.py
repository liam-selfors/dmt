# hotdocs-criterion: sha256:4fea35e144207c63404f55e74b840c617ceba74e3de40e494cc1f711f0354d78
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
    return next(
        p for p in Path(constraint_fixtures.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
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


class SqliteConnection:
    """A connectors-style Connection over sqlite3, exposing only the members
    run_fixtures uses."""

    adapter_type = "duckdb"

    def __init__(self):
        self._conn = sqlite3.connect(":memory:", isolation_level=None)

    def execute(self, sql, params=None):
        cur = self._conn.cursor()
        try:
            cur.execute(sql, list(params) if params is not None else [])
        finally:
            cur.close()

    def query(self, sql, params=None):
        cur = self._conn.cursor()
        try:
            cur.execute(sql, list(params) if params is not None else [])
            names = [d[0].lower() for d in (cur.description or [])]
            return [dict(zip(names, row)) for row in cur.fetchall()]
        finally:
            cur.close()

    def begin(self):
        if not self._conn.in_transaction:
            self._conn.execute("BEGIN")

    def rollback(self):
        if self._conn.in_transaction:
            self._conn.execute("ROLLBACK")

    def close(self):
        self._conn.close()


def _column(name, type_, nullable=False):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key, unique_keys, foreign_keys, checks):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "main",
        "source_name": None, "description": "", "subject_area": None, "tags": [],
        "owner": None, "meta": {}, "columns": columns, "primary_key": primary_key,
        "unique_keys": unique_keys, "foreign_keys": foreign_keys, "checks": checks,
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    manifest_types = _load_dep("manifest-types")
    customers = _node(
        "customers",
        [_column("id", "bigint"), _column("email", "string")],
        {"name": "pk_customers", "columns": ["id"], "enforcement": "native"},
        [{"name": "uk_customers_email", "columns": ["email"], "enforcement": "native"}],
        [],
        [{"name": "ck_customers_email", "expression": "length(email) >= 3",
          "enforcement": "native"}],
    )
    orders = _node(
        "orders",
        [_column("id", "bigint"), _column("customer_id", "bigint"),
         _column("amount", "integer")],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        [],
        [{"name": "fk_orders_customer", "columns": ["customer_id"],
          "ref_unique_id": "entity.shop.customers", "referenced_columns": ["id"],
          "on_delete": "no_action", "on_update": "no_action",
          "cardinality": "many_to_one", "optional": False, "enforcement": "test"}],
        [{"name": "ck_orders_amount", "expression": "amount >= 0",
          "enforcement": "test"}],
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customers": customers,
            "entity.shop.orders": orders,
        },
    }
    return manifest_types.manifest_from_dict(d)


MODES = {
    "entity.shop.customers": {
        "pk_customers": "native",
        "uk_customers_email": "native",
        "ck_customers_email": "native",
    },
    "entity.shop.orders": {
        "pk_orders": "native",
        "fk_orders_customer": "test",
        "ck_orders_amount": "test",
    },
}


FIXTURE_YAML = "\n".join([
    "version: 1",
    "fixtures:",
    "  - name: one_customer",
    "    insert:",
    "      customers:",
    "        - {id: 1, email: " + repr("a@example.com") + "}",
    "    expect: accepted",
    "  - name: orphan_order",
    "    setup: [one_customer]",
    "    insert:",
    "      orders:",
    "        - {id: 1, customer_id: 99, amount: 5}",
    "    expect: caught",
    "    constraint: fk_orders_customer",
    "  - name: negative_amount",
    "    setup: [one_customer]",
    "    insert:",
    "      orders:",
    "        - {id: 2, customer_id: 1, amount: -5}",
    "    expect: caught",
    "    constraint: ck_orders_amount",
    "  - name: short_email",
    "    insert:",
    "      customers:",
    "        - {id: 2, email: " + repr("a") + "}",
    "    expect: rejected",
    "    constraint: ck_customers_email",
    "  - name: email_twice",
    "    insert:",
    "      customers:",
    "        - {id: 3, email: " + repr("x@example.com") + "}",
    "        - {id: 4, email: " + repr("x@example.com") + "}",
    "    expect: rejected",
    "    constraint: uk_customers_email",
    "  - name: good_order",
    "    setup: [one_customer]",
    "    insert:",
    "      orders:",
    "        - {id: 3, customer_id: 1, amount: 10}",
    "    expect: accepted",
    "",
])


def _database():
    conn = SqliteConnection()
    conn.execute(
        "CREATE TABLE main.customers ("
        "id INTEGER NOT NULL PRIMARY KEY, "
        "email VARCHAR NOT NULL, "
        "CONSTRAINT uk_customers_email UNIQUE (email), "
        "CONSTRAINT ck_customers_email CHECK (length(email) >= 3))"
    )
    # The foreign key and the amount check are test-mode: not declared.
    conn.execute(
        "CREATE TABLE main.orders ("
        "id INTEGER NOT NULL PRIMARY KEY, "
        "customer_id INTEGER NOT NULL, "
        "amount INTEGER NOT NULL)"
    )
    # Committed order that already violates the foreign key.
    conn.execute(
        "INSERT INTO main.orders (id, customer_id, amount) VALUES (?, ?, ?)",
        [50, 77, 1],
    )
    return conn


def test_ac_fix_007_outcomes(tmp_path):
    project = tmp_path / "project"
    (project / "fixtures").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "fixtures" / "shop.yml").write_text(FIXTURE_YAML)

    manifest = _manifest()
    dialect_core = _load_dep("dialect-core")
    dialect = dialect_core.BaseDialect(quoting=False)

    fixtures = constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)
    conn = _database()
    try:
        run = constraint_fixtures.run_fixtures(fixtures, manifest, MODES, conn, dialect)
        committed = conn.query("SELECT id, customer_id, amount FROM main.orders")
    finally:
        conn.close()

    results = {field(r, "name"): r for r in field(run, "results")}
    assert set(results) >= {
        "one_customer", "orphan_order", "negative_amount",
        "short_email", "email_twice", "good_order",
    }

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

    good = results["good_order"]
    assert field(good, "outcome") == "accepted"

    # The committed violating order is still there, untouched.
    assert committed == [{"id": 50, "customer_id": 77, "amount": 1}]