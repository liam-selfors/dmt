# hotdocs-criterion: sha256:3528ed0657e14fe24446448d03d7016c40ab7ff2b6e778bfcf7e304509463bb2
import importlib.util
import os
import sqlite3
import sys
from pathlib import Path

import constraint_fixtures


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def gen_dirs():
    dirs = []
    here = Path(constraint_fixtures.__file__).resolve()
    for p in here.parents:
        if p.name == "gen" and p not in dirs:
            dirs.append(p)
    cwd_gen = Path(os.getcwd()).resolve() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in dirs:
        dirs.append(cwd_gen)
    return dirs


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = None
    for gen in gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path = flat
            break
        if pkg.is_file():
            path = pkg
            break
    assert path is not None, "dependency " + slug + " not found"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


class SqliteConnection:
    adapter_type = "duckdb"

    def __init__(self):
        self._conn = sqlite3.connect(":memory:", isolation_level=None)

    def execute(self, sql, params=None):
        cur = self._conn.cursor()
        try:
            cur.execute(sql, list(params or []))
        finally:
            cur.close()

    def query(self, sql, params=None):
        cur = self._conn.cursor()
        try:
            cur.execute(sql, list(params or []))
            cols = [d[0].lower() for d in (cur.description or [])]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        finally:
            cur.close()
        return rows

    def begin(self):
        if not self._conn.in_transaction:
            self._conn.execute("BEGIN")

    def rollback(self):
        if self._conn.in_transaction:
            self._conn.execute("ROLLBACK")


def column(name, type_, nullable=True):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def node(name, columns, primary_key, unique_keys, foreign_keys, checks):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
            "name": name, "database": None, "schema": "main", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns, "primary_key": primary_key, "unique_keys": unique_keys,
            "foreign_keys": foreign_keys, "checks": checks, "indexes": [], "physical": {},
            "grants": [], "renamed_from": None, "original_file_path": "models/shop.yml"}


def build_manifest(manifest_types):
    customer = node(
        "customer",
        [column("id", "integer", False), column("email", "string")],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "native"},
        [{"name": "uq_customer_email", "columns": ["email"], "enforcement": "native"}],
        [],
        [{"name": "ck_customer_email", "expression": "length(email) >= 5", "enforcement": "native"}],
    )
    orders = node(
        "orders",
        [column("id", "integer", False), column("customer_id", "integer"), column("amount", "integer")],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        [],
        [{"name": "fk_orders_customer", "columns": ["customer_id"],
          "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
          "on_delete": "no_action", "on_update": "no_action",
          "cardinality": "many_to_one", "optional": False, "enforcement": "test"}],
        [{"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "test"}],
    )
    d = {"metadata": manifest_types.new_metadata(), "project_name": "shop", "target_name": "dev",
         "adapter_type": "duckdb",
         "defaults": {"enforcement": "auto", "strict_constraints": False},
         "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders}}
    return manifest_types.manifest_from_dict(d)


MODES = {
    "entity.shop.customer": {"pk_customer": "native", "uq_customer_email": "native",
                             "ck_customer_email": "native"},
    "entity.shop.orders": {"pk_orders": "native", "fk_orders_customer": "test",
                           "ck_orders_amount": "test"},
}


def build_database():
    conn = SqliteConnection()
    conn.execute(
        "CREATE TABLE main.customer (id INTEGER NOT NULL, email VARCHAR, "
        "CONSTRAINT pk_customer PRIMARY KEY (id), "
        "CONSTRAINT uq_customer_email UNIQUE (email), "
        "CONSTRAINT ck_customer_email CHECK (length(email) >= 5))"
    )
    conn.execute(
        "CREATE TABLE main.orders (id INTEGER NOT NULL, customer_id INTEGER, amount INTEGER, "
        "CONSTRAINT pk_orders PRIMARY KEY (id))"
    )
    return conn


FIXTURES_MAIN = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    insert:\n"
    "      customer:\n"
    "        - {id: 1, email: \"a@example.com\"}\n"
    "    expect: accepted\n"
    "  - name: orphan_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99, amount: 5}\n"
    "    expect: caught\n"
    "  - name: negative_amount\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 2, customer_id: null, amount: -1}\n"
    "    expect: rejected\n"
    "  - name: short_email\n"
    "    insert:\n"
    "      customer:\n"
    "        - {id: 2, email: \"x\"}\n"
    "    expect: rejected\n"
    "  - name: good_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 3, customer_id: 1, amount: 10}\n"
    "    expect: accepted\n"
    "  - name: email_twice\n"
    "    insert:\n"
    "      customer:\n"
    "        - {id: 3, email: \"b@example.com\"}\n"
    "        - {id: 4, email: \"b@example.com\"}\n"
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


def run(tmp_path, text):
    manifest_types = load_dep("manifest-types")
    dialect_core = load_dep("dialect-core")
    project = tmp_path / "project"
    (project / "fixtures").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "fixtures" / "shop.yml").write_text(text)
    manifest = build_manifest(manifest_types)
    fixtures = constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)
    conn = build_database()
    dialect = dialect_core.BaseDialect(quoting=False)
    run_result = constraint_fixtures.run_fixtures(fixtures, manifest, MODES, conn, dialect)
    return {field(r, "name"): r for r in field(run_result, "results")}


def test_statuses_and_messages(tmp_path):
    results = run(tmp_path, FIXTURES_MAIN)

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


def test_accepted_caught_and_caught_accepted(tmp_path):
    results = run(tmp_path, FIXTURES_SECOND)

    r = results["lone_orphan"]
    assert field(r, "status") == "fail"
    assert field(r, "message") == "caught by foreign_key__orders__fk_orders_customer"

    r = results["fine"]
    assert field(r, "status") == "fail"
    assert field(r, "message") == "accepted and not caught"