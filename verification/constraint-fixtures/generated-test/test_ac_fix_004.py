# hotdocs-criterion: sha256:91208faec044d182fffbd67fc22d4f5add6e53d6dd0568b15627c9b59ea78ea1
import copy
import importlib.util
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


def _gen_dir():
    return next(
        p for p in Path(constraint_fixtures.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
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
    """A connectors-style Connection backed by sqlite, reporting adapter duckdb."""

    adapter_type = "duckdb"

    def __init__(self):
        self._conn = sqlite3.connect(":memory:", isolation_level=None)
        self._conn.execute("ATTACH DATABASE ':memory:' AS core")
        self._conn.execute(
            "CREATE TABLE core.customer (id BIGINT NOT NULL, email VARCHAR, "
            "CONSTRAINT pk_customer PRIMARY KEY (id))"
        )
        self._conn.execute(
            "CREATE TABLE core.orders (id BIGINT NOT NULL, customer_id BIGINT, "
            "amount INTEGER, CONSTRAINT pk_orders PRIMARY KEY (id))"
        )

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


def _column(name, type_text, nullable):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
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


def _manifest(mt):
    customer = _node(
        "customer",
        [_column("id", "bigint", False), _column("email", "string", True)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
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
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "test",
        }],
        [{"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "test"}],
    )
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    })


MODES = {
    "entity.shop.customer": {"pk_customer": "native"},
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


def test_ac_fix_004(tmp_path):
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    project = tmp_path / "project"
    (project / "fixtures").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "fixtures" / "shop.yml").write_text(FIXTURE_YAML)

    manifest = _manifest(mt)
    fixtures = constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)

    class NoNamesDialect(dc.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            caps = copy.deepcopy(self.capabilities)
            if isinstance(caps, dict):
                caps["constraint_names"] = False
            else:
                setattr(caps, "constraint_names", False)
            self.capabilities = caps

    base_run = constraint_fixtures.run_fixtures(
        fixtures, _manifest(mt), MODES, SqliteConnection(), dc.BaseDialect()
    )
    sub_run = constraint_fixtures.run_fixtures(
        fixtures, _manifest(mt), MODES, SqliteConnection(), NoNamesDialect()
    )

    base = _by_name(base_run)
    sub = _by_name(sub_run)

    dup = base["dup_named"]
    assert field(dup, "status") == "fail"
    assert field(dup, "outcome") == "rejected"
    assert field(dup, "message").startswith(
        "rejected, but the error does not name pk_customer: "
    )

    dup_sub = sub["dup_named"]
    assert field(dup_sub, "status") == "pass"
    assert field(dup_sub, "message").startswith("rejected: ")
    assert field(dup_sub, "message").endswith(
        " (constraint not checked: duckdb does not report constraint names)"
    )

    for results in (base, sub):
        orphan = results["orphan_named"]
        assert field(orphan, "status") == "fail"
        assert field(orphan, "message") == (
            "caught by foreign_key__orders__fk_orders_customer, none of them ck_orders_amount"
        )