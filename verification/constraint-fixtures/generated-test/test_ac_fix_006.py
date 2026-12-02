# hotdocs-criterion: sha256:89c262f84e82ff4032b4592d33d1f9f4d92ccb33aa6c3da3c8a04ed5f219da1b
import importlib.util
import os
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


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _col(name, type_, nullable=True):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _node(name, columns, pk, fks=None, checks=None):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
            "name": name, "database": None, "schema": "core", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns, "primary_key": pk, "unique_keys": [],
            "foreign_keys": fks or [], "checks": checks or [], "indexes": [],
            "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": "models/shop.yml"}


def _manifest():
    mt = _dep("manifest-types")
    customer = _node(
        "customer",
        [_col("id", "bigint", False), _col("email", "string", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        checks=[{"name": "ck_customer_email", "expression": "email LIKE '%@%'",
                 "enforcement": "auto"}],
    )
    orders = _node(
        "orders",
        [_col("id", "bigint", False), _col("customer_id", "bigint", False),
         _col("amount", "integer", False)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        fks=[{"name": "fk_orders_customer", "columns": ["customer_id"],
              "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
              "on_delete": "no_action", "on_update": "no_action",
              "cardinality": "many_to_one", "optional": False, "enforcement": "auto"}],
    )
    d = {"metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                      "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
         "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
         "defaults": {"enforcement": "auto", "strict_constraints": False},
         "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders}}
    return mt.manifest_from_dict(d)


MODES = {
    "entity.shop.customer": {"pk_customer": "native", "ck_customer_email": "native"},
    "entity.shop.orders": {"pk_orders": "native", "fk_orders_customer": "native"},
}


class FakeConnection:
    adapter_type = "duckdb"

    def __init__(self):
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, list(params) if params is not None else None))
        if sql.lstrip().upper().startswith("INSERT INTO CORE.CUSTOMER") and params:
            for v in params:
                if isinstance(v, str) and "@" not in v:
                    raise RuntimeError("CHECK constraint ck_customer_email violated")
        return None

    def query(self, sql, params=None):
        if sql.lstrip().upper().startswith("SELECT COUNT(*) AS DMT_COUNT FROM ("):
            return [{"dmt_count": 0}]
        return []

    def begin(self):
        return None

    def rollback(self):
        return None


FIXTURE_YAML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: good_order\n"
    "    insert:\n"
    "      customer:\n"
    "        - {id: 1, email: \"a@b.c\"}\n"
    "      orders:\n"
    "        - {id: 3, customer_id: 1, amount: 10}\n"
    "    expect: accepted\n"
    "  - name: two_rows\n"
    "    insert:\n"
    "      customer:\n"
    "        - {id: 5, email: \"x\"}\n"
    "        - {id: 6, email: \"e@f.g\"}\n"
    "    expect: rejected\n"
)


def _setup(tmp_path):
    manifest = _manifest()
    fdir = tmp_path / "fixtures"
    fdir.mkdir()
    (fdir / "shop.yml").write_text(FIXTURE_YAML)
    fixtures = constraint_fixtures.load_fixtures(str(tmp_path), ["fixtures"], manifest)
    by_name = {field(f, "name"): f for f in fixtures}
    return manifest, by_name


def _dialect():
    dc = _dep("dialect-core")
    return dc.BaseDialect()


def _inserts(conn):
    return [(s, p) for (s, p) in conn.executed if s.lstrip().upper().startswith("INSERT")]


def test_good_order_inserts_rows_in_order(tmp_path):
    manifest, by_name = _setup(tmp_path)
    conn = FakeConnection()
    constraint_fixtures.run_fixtures([by_name["good_order"]], manifest, MODES, conn, _dialect())
    expected = [
        ("INSERT INTO core.customer (id, email) VALUES (?, ?)", [1, "a@b.c"]),
        ("INSERT INTO core.orders (id, customer_id, amount) VALUES (?, ?, ?)", [3, 1, 10]),
    ]
    executed = conn.executed
    pos = 0
    for item in executed:
        if pos < len(expected) and item == expected[pos]:
            pos += 1
    assert pos == len(expected), executed


def test_rejected_first_row_stops_fixture(tmp_path):
    manifest, by_name = _setup(tmp_path)
    conn = FakeConnection()
    constraint_fixtures.run_fixtures([by_name["two_rows"]], manifest, MODES, conn, _dialect())
    inserts = _inserts(conn)
    assert len(inserts) == 1, inserts
    assert inserts[0] == ("INSERT INTO core.customer (id, email) VALUES (?, ?)", [5, "x"])