# hotdocs-criterion: sha256:f5609598dae3ef6a0ff5adf34491d510e2d5ab998bcfbb5a626aeafcb75f4e04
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


def _candidate_gen_dirs():
    seen = []
    starts = [Path(constraint_fixtures.__file__).resolve(), Path(__file__).resolve(), Path.cwd().resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_LOADED = {}


def _dep(slug):
    if slug in _LOADED:
        return _LOADED[slug]
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None or (existing_file and Path(existing_file).resolve() == path.resolve()):
            _LOADED[slug] = existing
            return existing
    assert path is not None, "cannot locate dependency " + slug
    module = load_module(str(path), module_name)
    _LOADED[slug] = module
    return module


def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key, foreign_keys, checks):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys, "checks": checks, "indexes": [], "physical": {},
        "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    manifest_types = _dep("manifest-types")
    customer = _node(
        "customer",
        [_column("customer_id", "bigint", False)],
        {"name": "pk_customer", "columns": ["customer_id"], "enforcement": "native"},
        [],
        [],
    )
    orders = _node(
        "orders",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", True),
            _column("amount", "integer", True),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["customer_id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "test",
        }],
        [{"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "native"}],
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders},
    }
    return manifest_types.manifest_from_dict(d)


def _dialect():
    return _dep("dialect-core").BaseDialect()


MODES = {
    "entity.shop.customer": {"pk_customer": "native"},
    "entity.shop.orders": {
        "pk_orders": "native",
        "fk_orders_customer": "test",
        "ck_orders_amount": "native",
    },
}


class SqliteConnection:
    adapter_type = "duckdb"

    def __init__(self):
        self._conn = sqlite3.connect(":memory:", isolation_level=None)
        self._conn.execute("ATTACH DATABASE ':memory:' AS core")

    def execute(self, sql, params=None):
        cur = self._conn.execute(sql, list(params) if params is not None else [])
        return cur.rowcount

    def query(self, sql, params=None):
        cur = self._conn.execute(sql, list(params) if params is not None else [])
        names = [d[0].lower() for d in (cur.description or [])]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def begin(self):
        if not self._conn.in_transaction:
            self._conn.execute("BEGIN")

    def rollback(self):
        if self._conn.in_transaction:
            self._conn.execute("ROLLBACK")


def _database():
    c = SqliteConnection()
    c.execute(
        "CREATE TABLE core.customer (customer_id BIGINT NOT NULL, "
        "CONSTRAINT pk_customer PRIMARY KEY (customer_id))"
    )
    c.execute(
        "CREATE TABLE core.orders (id BIGINT NOT NULL, customer_id BIGINT, amount INTEGER, "
        "CONSTRAINT pk_orders PRIMARY KEY (id), "
        "CONSTRAINT ck_orders_amount CHECK (amount >= 0))"
    )
    return c


FIXTURE_YAML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    insert:\n"
    "      customer:\n"
    "        - {customer_id: 1}\n"
    "    expect: accepted\n"
    "  - name: good_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 1, amount: 5}\n"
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
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: null, amount: -1}\n"
    "    expect: rejected\n"
    "    constraint: ck_orders_amount\n"
    "  - name: orphan_accepted\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99, amount: 5}\n"
    "    expect: accepted\n"
    "  - name: bad_customer\n"
    "    insert:\n"
    "      customer:\n"
    "        - {customer_id: 2}\n"
    "        - {customer_id: 2}\n"
    "    expect: accepted\n"
    "  - name: order_for_bad_customer\n"
    "    setup: [bad_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 2, amount: 5}\n"
    "    expect: accepted\n"
)


def _project(tmp_path):
    project = tmp_path / "proj"
    (project / "fixtures").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "fixtures" / "shop.yml").write_text(FIXTURE_YAML)
    return project


def test_full_run_summary_and_status(tmp_path):
    project = _project(tmp_path)
    manifest = _manifest()
    fixtures = constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)
    assert len(fixtures) == 7

    run = constraint_fixtures.run_fixtures(
        fixtures, manifest, MODES, _database(), _dialect()
    )

    summary = field(run, "summary")
    assert dict(summary) == {"pass": 4, "fail": 2, "error": 1}
    assert field(run, "status") == "fail"


def test_passing_subset_summary_and_status(tmp_path):
    project = _project(tmp_path)
    manifest = _manifest()
    fixtures = constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)
    chosen = [f for f in fixtures if field(f, "name") in ("one_customer", "good_order")]
    assert len(chosen) == 2

    run = constraint_fixtures.run_fixtures(
        chosen, manifest, MODES, _database(), _dialect()
    )

    summary = field(run, "summary")
    assert dict(summary) == {"pass": 2, "fail": 0, "error": 0}
    assert field(run, "status") == "pass"