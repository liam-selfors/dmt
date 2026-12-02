# hotdocs-criterion: sha256:1cc067a14c0039fda2f456be060a2c4e6fd43a0d16174f6935433d630ed4266a
import dataclasses
import copy
import importlib.util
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
        self.conn.execute(
            "CREATE TABLE core.customer (id INTEGER NOT NULL, email VARCHAR, "
            "CONSTRAINT pk_customer PRIMARY KEY (id))"
        )
        self.conn.execute(
            "CREATE TABLE core.orders (id INTEGER NOT NULL, customer_id INTEGER, amount INTEGER, "
            "CONSTRAINT pk_orders PRIMARY KEY (id), "
            "CONSTRAINT ck_orders_amount CHECK (amount >= 0))"
        )

    def execute(self, sql, params=None):
        self.conn.execute(sql, list(params) if params is not None else [])

    def query(self, sql, params=None):
        cur = self.conn.execute(sql, list(params) if params is not None else [])
        names = [d[0].lower() for d in (cur.description or [])]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def begin(self):
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN")

    def rollback(self):
        if self.conn.in_transaction:
            self.conn.execute("ROLLBACK")


def _column(name, type_, nullable=True):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _node(name, columns, primary_key, foreign_keys, checks):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
            "name": name, "database": None, "schema": "core", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns, "primary_key": primary_key, "unique_keys": [],
            "foreign_keys": foreign_keys, "checks": checks, "indexes": [], "physical": {},
            "grants": [], "renamed_from": None, "original_file_path": "models/shop.yml"}


def _manifest(mt):
    customer = _node(
        "customer",
        [_column("id", "integer", False), _column("email", "string")],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "native"},
        [], [],
    )
    orders = _node(
        "orders",
        [_column("id", "integer", False), _column("customer_id", "integer"),
         _column("amount", "integer")],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        [{"name": "fk_orders_customer", "columns": ["customer_id"],
          "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
          "on_delete": "no_action", "on_update": "no_action",
          "cardinality": "many_to_one", "optional": False, "enforcement": "test"}],
        [{"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "native"}],
    )
    d = {"metadata": mt.new_metadata(), "project_name": "shop", "target_name": "dev",
         "adapter_type": "duckdb",
         "defaults": {"enforcement": "auto", "strict_constraints": False},
         "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders}}
    return mt.manifest_from_dict(d)


MODES = {
    "entity.shop.customer": {"pk_customer": "native"},
    "entity.shop.orders": {"pk_orders": "native", "fk_orders_customer": "test",
                           "ck_orders_amount": "native"},
}

FIXTURE_YAML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    insert:\n"
    "      customer:\n"
    "        - {id: 1, email: \"a@b.c\"}\n"
    "    expect: accepted\n"
    "  - name: dup_named\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      customer:\n"
    "        - {id: 1, email: \"d@e.f\"}\n"
    "    expect: rejected_or_caught\n"
    "    constraint: pk_customer\n"
    "  - name: orphan_named\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99, amount: 5}\n"
    "    expect: caught\n"
    "    constraint: ck_orders_amount\n"
)


def _by_name(run):
    return {field(r, "name"): r for r in field(run, "results")}


def test_ac_fix_004_constraint_names(tmp_path):
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    project = tmp_path / "proj"
    (project / "fixtures").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "fixtures" / "shop.yml").write_text(FIXTURE_YAML)

    manifest = _manifest(mt)
    fixtures = constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)

    class NoNamesDialect(dc.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            caps = self.capabilities
            if dataclasses.is_dataclass(caps):
                caps = dataclasses.replace(caps, constraint_names=False)
            else:
                caps = copy.deepcopy(caps)
                caps.constraint_names = False
            self.capabilities = caps

    # Run with BaseDialect
    run1 = constraint_fixtures.run_fixtures(
        fixtures, _manifest(mt), MODES, SqliteConnection(), dc.BaseDialect())
    res1 = _by_name(run1)
    dup1 = res1["dup_named"]
    assert field(dup1, "status") == "fail"
    assert field(dup1, "outcome") == "rejected"
    assert field(dup1, "message").startswith(
        "rejected, but the error does not name pk_customer: ")

    # Run with the subclass whose constraint_names is false
    run2 = constraint_fixtures.run_fixtures(
        fixtures, _manifest(mt), MODES, SqliteConnection(), NoNamesDialect())
    res2 = _by_name(run2)
    dup2 = res2["dup_named"]
    assert field(dup2, "status") == "pass"
    msg2 = field(dup2, "message")
    assert msg2.startswith("rejected: ")
    assert msg2.endswith(" (constraint not checked: duckdb does not report constraint names)")

    for res in (res1, res2):
        orphan = res["orphan_named"]
        assert field(orphan, "status") == "fail"
        assert field(orphan, "message") == (
            "caught by foreign_key__orders__fk_orders_customer, none of them ck_orders_amount")