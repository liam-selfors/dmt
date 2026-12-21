# hotdocs-criterion: sha256:a9f01e6380454ecf9b96039eda9f908f05b390735500461843b6194f5f20978a
import importlib.util
import os
import sqlite3
import sys
from pathlib import Path

import pytest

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
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


class SqliteConnection:
    adapter_type = "duckdb"

    def __init__(self):
        self.conn = sqlite3.connect(":memory:", isolation_level=None)
        self.conn.execute("ATTACH DATABASE ':memory:' AS core")

    def execute(self, sql, params=None):
        cur = self.conn.cursor()
        cur.execute(sql, list(params) if params is not None else [])
        return None

    def query(self, sql, params=None):
        cur = self.conn.cursor()
        cur.execute(sql, list(params) if params is not None else [])
        if cur.description is None:
            return []
        cols = [d[0].lower() for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def begin(self):
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN")

    def rollback(self):
        if self.conn.in_transaction:
            self.conn.execute("ROLLBACK")


def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key, unique_keys, foreign_keys, checks):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "core",
        "source_name": None, "description": "", "subject_area": None, "tags": [],
        "owner": None, "meta": {}, "columns": columns, "primary_key": primary_key,
        "unique_keys": unique_keys, "foreign_keys": foreign_keys, "checks": checks,
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/shop.yml",
    }


def _manifest():
    mt = _load_dep("manifest-types")
    customers = _node(
        "customers",
        [_column("id", "integer", False), _column("email", "string(100)", False)],
        {"name": "pk_customers", "columns": ["id"], "enforcement": "auto"},
        [{"name": "uq_customers_email", "columns": ["email"], "enforcement": "auto"}],
        [],
        [{"name": "ck_customers_email", "expression": "length(email) >= 3",
          "enforcement": "auto"}],
    )
    orders = _node(
        "orders",
        [_column("id", "integer", False), _column("customer_id", "integer", True),
         _column("amount", "integer", False)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [],
        [{"name": "fk_orders_customer", "columns": ["customer_id"],
          "ref_unique_id": "entity.shop.customers", "referenced_columns": ["id"],
          "on_delete": "no_action", "on_update": "no_action",
          "cardinality": "many_to_one", "optional": False, "enforcement": "test"}],
        [{"name": "ck_orders_amount", "expression": "amount >= 0",
          "enforcement": "test"}],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customers": customers, "entity.shop.orders": orders},
    }
    return mt.manifest_from_dict(d)


MODES = {
    "entity.shop.customers": {
        "pk_customers": "native", "uq_customers_email": "native",
        "ck_customers_email": "native",
    },
    "entity.shop.orders": {
        "pk_orders": "native", "fk_orders_customer": "test",
        "ck_orders_amount": "test",
    },
}


def _database():
    c = SqliteConnection()
    c.execute(
        "CREATE TABLE core.customers (id INTEGER NOT NULL, email VARCHAR(100) NOT NULL, "
        "CONSTRAINT pk_customers PRIMARY KEY (id), "
        "CONSTRAINT uq_customers_email UNIQUE (email), "
        "CONSTRAINT ck_customers_email CHECK (length(email) >= 3))"
    )
    c.execute(
        "CREATE TABLE core.orders (id INTEGER NOT NULL, customer_id INTEGER, "
        "amount INTEGER NOT NULL, CONSTRAINT pk_orders PRIMARY KEY (id))"
    )
    return c


def _dialect():
    dc = _load_dep("dialect-core")
    return dc.BaseDialect()


def _write_fixtures(project_dir, text):
    fdir = os.path.join(project_dir, "fixtures")
    os.makedirs(fdir, exist_ok=True)
    with open(os.path.join(fdir, "shop.yml"), "w", encoding="utf-8") as fh:
        fh.write(text)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w", encoding="utf-8") as fh:
        fh.write("name: shop\nconfig-version: 1\n")


FIXTURES_MAIN = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    insert:\n"
    "      customers:\n"
    "        - {id: 1, email: 'a@example.com'}\n"
    "    expect: accepted\n"
    "  - name: orphan_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99, amount: 5}\n"
    "    expect: caught\n"
    "  - name: negative_amount\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 2, customer_id: 1, amount: -5}\n"
    "    expect: rejected\n"
    "  - name: short_email\n"
    "    insert:\n"
    "      customers:\n"
    "        - {id: 2, email: 'x'}\n"
    "    expect: rejected\n"
    "  - name: good_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 3, customer_id: 1, amount: 10}\n"
    "    expect: accepted\n"
    "  - name: email_twice\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      customers:\n"
    "        - {id: 3, email: 'a@example.com'}\n"
    "    expect: caught\n"
)

FIXTURES_SECOND = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: lone_orphan\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 9, customer_id: 98, amount: 1}\n"
    "    expect: accepted\n"
    "  - name: fine\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 8, customer_id: null, amount: 1}\n"
    "    expect: caught\n"
)


def _run(tmp_path, text):
    project_dir = str(tmp_path)
    _write_fixtures(project_dir, text)
    manifest = _manifest()
    fixtures = constraint_fixtures.load_fixtures(project_dir, ["fixtures"], manifest)
    run = constraint_fixtures.run_fixtures(
        fixtures, manifest, MODES, _database(), _dialect()
    )
    return {field(r, "name"): r for r in field(run, "results")}


def test_ac_fix_008_statuses_and_messages(tmp_path):
    results = _run(tmp_path / "p1", FIXTURES_MAIN)

    r = results["one_customer"]
    assert field(r, "status") == "pass"
    assert field(r, "message") == "accepted"

    r = results["orphan_order"]
    assert field(r, "status") == "pass"
    assert field(r, "message") == "caught by foreign_key__orders__fk_orders_customer"

    r = results["negative_amount"]
    assert field(r, "status") == "fail"
    assert field(r, "message").startswith("not rejected by the database; caught by ")
    assert "ck_orders_amount" in field(r, "message")

    r = results["short_email"]
    assert field(r, "status") == "pass"
    assert field(r, "message").startswith("rejected: ")

    r = results["good_order"]
    assert field(r, "status") == "pass"
    assert field(r, "message") == "accepted"

    r = results["email_twice"]
    assert field(r, "status") == "fail"
    assert field(r, "message").startswith("rejected by the database: ")


def test_ac_fix_008_accepted_caught_mismatch(tmp_path):
    results = _run(tmp_path / "p2", FIXTURES_SECOND)

    r = results["lone_orphan"]
    assert field(r, "status") == "fail"
    assert field(r, "message") == "caught by foreign_key__orders__fk_orders_customer"

    r = results["fine"]
    assert field(r, "status") == "fail"
    assert field(r, "message") == "accepted and not caught"