# hotdocs-criterion: sha256:a159b05647764c533fae2363b044faaa96a8249c01b0ffb03004448e176dde4e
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


class RecordingConnection:
    """A connectors-style Connection over sqlite, recording every execute()."""

    adapter_type = "duckdb"

    def __init__(self):
        self._db = sqlite3.connect(":memory:", isolation_level=None)
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("ATTACH DATABASE ':memory:' AS core")
        self._db.execute(
            "CREATE TABLE core.customer ("
            "id INTEGER NOT NULL PRIMARY KEY, "
            "email TEXT NOT NULL CHECK (email LIKE '%@%'))"
        )
        self._db.execute(
            "CREATE TABLE core.orders ("
            "id INTEGER NOT NULL PRIMARY KEY, "
            "customer_id INTEGER NOT NULL REFERENCES customer (id), "
            "amount INTEGER NOT NULL)"
        )
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, None if params is None else list(params)))
        if params is None:
            self._db.execute(sql)
        else:
            self._db.execute(sql, list(params))

    def query(self, sql, params=None):
        cur = self._db.execute(sql) if params is None else self._db.execute(sql, list(params))
        names = [d[0].lower() for d in (cur.description or [])]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def begin(self):
        if not self._db.in_transaction:
            self._db.execute("BEGIN")

    def rollback(self):
        if self._db.in_transaction:
            self._db.execute("ROLLBACK")


def _column(name, type_text):
    return {
        "name": name, "type": type_text, "nullable": False, "default": None,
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
    manifest_types = _load_dep("manifest-types")
    customer = _node(
        "customer",
        [_column("id", "bigint"), _column("email", "string")],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
        [{"name": "ck_customer_email", "expression": "email LIKE '%@%'",
          "enforcement": "auto"}],
    )
    orders = _node(
        "orders",
        [_column("id", "bigint"), _column("customer_id", "bigint"),
         _column("amount", "bigint")],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{"name": "fk_orders_customer", "columns": ["customer_id"],
          "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
          "on_delete": "no_action", "on_update": "no_action",
          "cardinality": "many_to_one", "optional": False, "enforcement": "auto"}],
        [],
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders},
    }
    return manifest_types.manifest_from_dict(d)


MODES = {
    "entity.shop.customer": {"pk_customer": "native", "ck_customer_email": "native"},
    "entity.shop.orders": {"pk_orders": "native", "fk_orders_customer": "native"},
}


def _dialect():
    dialect_core = _load_dep("dialect-core")
    return dialect_core.BaseDialect(quoting=False)


def _write_project(tmp_path, fixture_text):
    project = tmp_path / "project"
    (project / "fixtures").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "fixtures" / "shop.yml").write_text(fixture_text)
    return str(project)


GOOD_FIXTURES = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    insert:\n"
    "      customer:\n"
    "        - id: 1\n"
    "          email: " + '"a@b.c"' + "\n"
    "    expect: accepted\n"
    "  - name: good_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - id: 3\n"
    "          customer_id: 1\n"
    "          amount: 10\n"
    "    expect: accepted\n"
)

TWO_ROWS_FIXTURES = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: two_rows\n"
    "    insert:\n"
    "      customer:\n"
    "        - id: 5\n"
    "          email: " + '"x"' + "\n"
    "        - id: 6\n"
    "          email: " + '"e@f.g"' + "\n"
    "    expect: rejected\n"
)


def _is_subsequence(needles, haystack):
    it = iter(haystack)
    return all(any(item == n for item in it) for n in needles)


def test_good_order_inserts_rows_in_order_with_params(tmp_path):
    manifest = _manifest()
    project = _write_project(tmp_path, GOOD_FIXTURES)
    fixtures = constraint_fixtures.load_fixtures(project, ["fixtures"], manifest)
    names = [field(f, "name") for f in fixtures]
    assert "good_order" in names

    conn = RecordingConnection()
    constraint_fixtures.run_fixtures(
        [f for f in fixtures if field(f, "name") == "good_order"]
        + [f for f in fixtures if field(f, "name") != "good_order"],
        manifest, MODES, conn, _dialect(),
    )

    expected = [
        ("INSERT INTO core.customer (id, email) VALUES (?, ?)", [1, "a@b.c"]),
        ("INSERT INTO core.orders (id, customer_id, amount) VALUES (?, ?, ?)", [3, 1, 10]),
    ]
    assert _is_subsequence(expected, conn.executed), conn.executed


def test_first_rejected_row_stops_fixture(tmp_path):
    manifest = _manifest()
    project = _write_project(tmp_path, TWO_ROWS_FIXTURES)
    fixtures = constraint_fixtures.load_fixtures(project, ["fixtures"], manifest)
    assert [field(f, "name") for f in fixtures] == ["two_rows"]

    conn = RecordingConnection()
    constraint_fixtures.run_fixtures(fixtures, manifest, MODES, conn, _dialect())

    inserts = [
        (sql, params) for sql, params in conn.executed
        if sql.lstrip().upper().startswith("INSERT")
    ]
    assert len(inserts) == 1, conn.executed