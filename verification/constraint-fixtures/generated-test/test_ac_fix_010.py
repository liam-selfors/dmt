# hotdocs-criterion: sha256:aa70badb532bd9e1ace9f1689d8a768c1805b91353642a9a4f6cc9a48705f6d9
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


def _candidate_gen_dirs():
    seen = []

    def add(p):
        try:
            p = Path(p).resolve()
        except Exception:
            return
        if p.is_dir() and p not in seen:
            seen.append(p)

    try:
        here = Path(constraint_fixtures.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                add(p)
            add(p / "gen")
    except Exception:
        pass
    cwd = Path(os.getcwd()).resolve()
    for p in [cwd] + list(cwd.parents):
        if p.name == "gen":
            add(p)
        add(p / "gen")
    for entry in sys.path:
        if not entry:
            continue
        try:
            e = Path(entry).resolve()
        except Exception:
            continue
        for p in [e] + list(e.parents):
            if p.name == "gen":
                add(p)
            add(p / "gen")
    return seen


def _dep(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        path = flat if flat.is_file() else base / module_name / "__init__.py"
        if not path.is_file():
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    pytest.fail("could not locate dependency " + slug)


def _column(name, type_, nullable=True):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key, foreign_keys, checks):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "core",
        "source_name": None, "description": "", "subject_area": None, "tags": [],
        "owner": None, "meta": {}, "columns": columns, "primary_key": primary_key,
        "unique_keys": [], "foreign_keys": foreign_keys, "checks": checks,
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _dep("manifest-types", "manifest_from_dict")
    customer = _node(
        "customer",
        [_column("customer_id", "bigint", False), _column("email", "string", False)],
        {"name": "pk_customer", "columns": ["customer_id"], "enforcement": "native"},
        [],
        [{"name": "ck_customer_email", "expression": "length(email) >= 5",
          "enforcement": "native"}],
    )
    orders = _node(
        "orders",
        [_column("id", "bigint", False), _column("customer_id", "bigint", True),
         _column("amount", "integer", True)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        [{"name": "fk_orders_customer", "columns": ["customer_id"],
          "ref_unique_id": "entity.shop.customer",
          "referenced_columns": ["customer_id"], "on_delete": "no_action",
          "on_update": "no_action", "cardinality": "many_to_one",
          "optional": False, "enforcement": "test"}],
        [],
    )
    d = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z",
                     "invocation_id": "00000000-0000-0000-0000-000000000000"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders},
    }
    return mt.manifest_from_dict(d)


MODES = {
    "entity.shop.customer": {"pk_customer": "native", "ck_customer_email": "native"},
    "entity.shop.orders": {"pk_orders": "native", "fk_orders_customer": "test"},
}


FIXTURE_YAML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    insert:\n"
    "      customer:\n"
    "        - {customer_id: 1, email: 'alice@example.com'}\n"
    "    expect: accepted\n"
    "  - name: orphan_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99, amount: 5}\n"
    "    expect: caught\n"
    "    constraint: fk_orders_customer\n"
    "  - name: short_email\n"
    "    insert:\n"
    "      customer:\n"
    "        - {customer_id: 2, email: x}\n"
    "    expect: rejected\n"
    "  - name: bad_setup\n"
    "    setup: [short_email]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 2, customer_id: 1, amount: 1}\n"
    "    expect: accepted\n"
)


class SqliteConnection:
    adapter_type = "duckdb"

    def __init__(self):
        self.calls = []
        self.conn = sqlite3.connect(":memory:", isolation_level=None)
        self.conn.execute("ATTACH DATABASE ':memory:' AS core")
        self.conn.execute(
            "CREATE TABLE core.customer (customer_id INTEGER NOT NULL PRIMARY KEY, "
            "email VARCHAR NOT NULL CHECK (length(email) >= 5))"
        )
        self.conn.execute(
            "CREATE TABLE core.orders (id INTEGER NOT NULL PRIMARY KEY, "
            "customer_id INTEGER, amount INTEGER)"
        )

    def execute(self, sql, params=None):
        self.calls.append("execute")
        self.conn.execute(sql, list(params) if params else [])

    def query(self, sql, params=None):
        self.calls.append("query")
        cur = self.conn.execute(sql, list(params) if params else [])
        names = [d[0].lower() for d in (cur.description or [])]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def begin(self):
        self.calls.append("begin")
        self.conn.execute("BEGIN")

    def rollback(self):
        self.calls.append("rollback")
        if self.conn.in_transaction:
            self.conn.execute("ROLLBACK")


class BigQueryConnection(SqliteConnection):
    adapter_type = "bigquery"


class FailingBeginConnection(SqliteConnection):
    def __init__(self):
        super().__init__()
        self._begun = 0

    def begin(self):
        self._begun += 1
        if self._begun == 1:
            self.calls.append("begin")
            raise RuntimeError("boom")
        super().begin()


@pytest.fixture
def setup(tmp_path):
    project = tmp_path / "project"
    (project / "fixtures").mkdir(parents=True)
    (project / "fixtures" / "shop.yml").write_text(FIXTURE_YAML)
    manifest = _manifest()
    fixtures = constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)
    by_name = {field(f, "name"): f for f in fixtures}
    dialect_core = _dep("dialect-core", "BaseDialect")
    return manifest, fixtures, by_name, dialect_core


def _results_by_name(run):
    return {field(r, "name"): r for r in field(run, "results")}


def test_bad_setup_is_error_with_setup_rejected_message(setup):
    manifest, fixtures, by_name, dialect_core = setup
    conn = SqliteConnection()
    run = constraint_fixtures.run_fixtures(
        fixtures, manifest, MODES, conn, dialect_core.BaseDialect()
    )
    results = _results_by_name(run)
    assert set(results) == {"one_customer", "orphan_order", "short_email", "bad_setup"}
    bad = results["bad_setup"]
    assert field(bad, "status") == "error"
    assert field(bad, "outcome") is None
    assert field(bad, "message").startswith("setup fixture short_email was rejected: ")


def test_bigquery_fixture_errors_without_touching_connection(setup):
    manifest, fixtures, by_name, dialect_core = setup
    conn = BigQueryConnection()
    run = constraint_fixtures.run_fixtures(
        [by_name["one_customer"]], manifest, MODES, conn, dialect_core.BaseDialect()
    )
    results = field(run, "results")
    assert len(results) == 1
    r = results[0]
    assert field(r, "name") == "one_customer"
    assert field(r, "status") == "error"
    assert field(r, "outcome") is None
    assert field(r, "message") == (
        "fixtures need a transaction to roll back, which dmt does not use on bigquery"
    )
    assert "begin" not in conn.calls
    assert "execute" not in conn.calls
    assert "query" not in conn.calls


def test_begin_failure_errors_fixture_and_run_continues(setup):
    manifest, fixtures, by_name, dialect_core = setup
    conn = FailingBeginConnection()
    run = constraint_fixtures.run_fixtures(
        [by_name["orphan_order"], by_name["one_customer"]],
        manifest, MODES, conn, dialect_core.BaseDialect(),
    )
    results = _results_by_name(run)
    orphan = results["orphan_order"]
    assert field(orphan, "status") == "error"
    assert field(orphan, "outcome") is None
    assert field(orphan, "message") == "boom"

    # rollback was called for orphan_order: after the failing begin and
    # before the next fixture's begin
    begins = [i for i, c in enumerate(conn.calls) if c == "begin"]
    assert len(begins) >= 2
    between = conn.calls[begins[0] + 1:begins[1]]
    assert "rollback" in between

    one = results["one_customer"]
    assert field(one, "status") == "pass"