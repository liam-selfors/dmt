# hotdocs-criterion: sha256:ab78d4d0adff5cb1228f628a3e67b60f8f2dd0f81aa9346ebcc2f276bfc002cb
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
        self._conn = sqlite3.connect(":memory:", isolation_level=None)

    def execute(self, sql, params=None):
        self._conn.execute(sql, list(params) if params else [])
        return None

    def query(self, sql, params=None):
        cur = self._conn.execute(sql, list(params) if params else [])
        if cur.description is None:
            return []
        cols = [d[0].lower() for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def begin(self):
        if not self._conn.in_transaction:
            self._conn.execute("BEGIN")

    def rollback(self):
        if self._conn.in_transaction:
            self._conn.execute("ROLLBACK")


def _make_database():
    conn = SqliteConnection()
    conn.execute(
        "CREATE TABLE customers (id BIGINT NOT NULL PRIMARY KEY, name VARCHAR NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE orders (id BIGINT NOT NULL PRIMARY KEY, "
        "customer_id BIGINT NOT NULL, amount BIGINT NOT NULL)"
    )
    return conn


def _column(name, type_text):
    return {
        "name": name, "type": type_text, "nullable": False, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key, foreign_keys, checks):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "main", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys, "checks": checks, "indexes": [], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": "models/shop.yml",
    }


def _manifest():
    mt = _load_dep("manifest-types")
    customers = _node(
        "customers",
        [_column("id", "bigint"), _column("name", "string")],
        {"name": "pk_customers", "columns": ["id"], "enforcement": "native"},
        [],
        [],
    )
    orders = _node(
        "orders",
        [_column("id", "bigint"), _column("customer_id", "bigint"), _column("amount", "bigint")],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customers", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "test",
        }],
        [{"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "test"}],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customers": customers, "entity.shop.orders": orders},
    }
    return mt.manifest_from_dict(d)


MODES = {
    "entity.shop.customers": {"pk_customers": "native"},
    "entity.shop.orders": {
        "pk_orders": "native",
        "fk_orders_customer": "test",
        "ck_orders_amount": "test",
    },
}


FIXTURE_YAML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    description: A single good customer\n"
    "    insert:\n"
    "      customers:\n"
    "        - {id: 1, name: alice}\n"
    "    expect: accepted\n"
    "  - name: good_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 1, amount: 5}\n"
    "    expect: accepted\n"
    "  - name: same_id_customer\n"
    "    insert:\n"
    "      customers:\n"
    "        - {id: 1, name: zed}\n"
    "    expect: accepted\n"
    "  - name: dup_customer\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      customers:\n"
    "        - {id: 1, name: bob}\n"
    "    expect: rejected\n"
    "  - name: negative_amount\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 3, customer_id: 1, amount: -1}\n"
    "    expect: accepted\n"
    "  - name: orphan_expected_rejected\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 2, customer_id: 99, amount: 5}\n"
    "    expect: rejected\n"
    "  - name: clashing_setup\n"
    "    setup: [one_customer, same_id_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 4, customer_id: 1, amount: 1}\n"
    "    expect: accepted\n"
)


def _load(tmp_path, manifest):
    project = tmp_path / "project"
    (project / "fixtures").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "fixtures" / "shop.yml").write_text(FIXTURE_YAML)
    return constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)


def _describe(run):
    out = []
    for r in field(run, "results"):
        out.append((field(r, "name"), field(r, "outcome"), field(r, "status"), field(r, "message")))
    return out


def test_summary_and_status_full_set(tmp_path):
    dialect_core = _load_dep("dialect-core")
    manifest = _manifest()
    fixtures = _load(tmp_path, manifest)
    assert len(fixtures) == 7
    conn = _make_database()
    run = constraint_fixtures.run_fixtures(
        fixtures, manifest, MODES, conn, dialect_core.BaseDialect()
    )
    assert dict(field(run, "summary")) == {"pass": 4, "fail": 2, "error": 1}, _describe(run)
    assert field(run, "status") == "fail", _describe(run)


def test_summary_and_status_good_subset(tmp_path):
    dialect_core = _load_dep("dialect-core")
    manifest = _manifest()
    fixtures = _load(tmp_path, manifest)
    subset = [f for f in fixtures if field(f, "name") in ("one_customer", "good_order")]
    assert len(subset) == 2
    conn = _make_database()
    run = constraint_fixtures.run_fixtures(
        subset, manifest, MODES, conn, dialect_core.BaseDialect()
    )
    assert dict(field(run, "summary")) == {"pass": 2, "fail": 0, "error": 0}, _describe(run)
    assert field(run, "status") == "pass", _describe(run)