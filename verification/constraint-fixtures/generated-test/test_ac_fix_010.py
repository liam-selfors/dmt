# hotdocs-criterion: sha256:d9c2dee9819e269f8b475e0cfcb432be58eebd1bd99bebdd41e0b468a38a2aab
import dataclasses
import importlib.util
import os
import re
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


def _dep_path(base, module_name):
    try:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    except OSError:
        return None
    return None


def _candidate_roots():
    starts = []
    try:
        starts.append(Path(constraint_fixtures.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    try:
        starts.append(Path(os.getcwd()).resolve())
    except Exception:
        pass
    seen = []
    for s in starts:
        for p in [s] + list(s.parents):
            if p not in seen:
                seen.append(p)
    for entry in sys.path:
        try:
            p = Path(entry or os.getcwd()).resolve()
        except Exception:
            continue
        if p not in seen:
            seen.append(p)
        try:
            if p.is_dir():
                for child in p.iterdir():
                    if child.is_dir() and child not in seen:
                        seen.append(child)
        except OSError:
            pass
    return seen


def _try_load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.isfile(f):
            return existing
    for p in _candidate_roots():
        if p.name == "gen":
            path = _dep_path(p / slug, module_name)
        else:
            path = _dep_path(p / "gen" / slug, module_name)
        if path is not None:
            try:
                return load_module(str(path), module_name)
            except Exception:
                continue
    return None


# ---------------------------------------------------------------------------
# Duck-typed stand-ins, used only when the real dependency cannot be located.
# They follow the documented manifest-types and dialect-core shapes.
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class _Column:
    name: str = None
    type: str = None
    nullable: bool = True
    default: object = None
    identity: bool = False
    description: str = ""
    classification: object = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: object = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: object = None


@dataclasses.dataclass
class _KeyConstraint:
    name: str = None
    columns: list = dataclasses.field(default_factory=list)
    enforcement: str = "auto"


@dataclasses.dataclass
class _ForeignKey:
    name: str = None
    columns: list = dataclasses.field(default_factory=list)
    ref_unique_id: str = None
    referenced_columns: list = dataclasses.field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclasses.dataclass
class _Check:
    name: str = None
    expression: str = None
    enforcement: str = "auto"


@dataclasses.dataclass
class _Node:
    unique_id: str = None
    resource_type: str = None
    package: str = None
    name: str = None
    database: object = None
    schema: str = None
    source_name: object = None
    description: str = ""
    subject_area: object = None
    tags: list = dataclasses.field(default_factory=list)
    owner: object = None
    meta: dict = dataclasses.field(default_factory=dict)
    columns: list = dataclasses.field(default_factory=list)
    primary_key: object = None
    unique_keys: list = dataclasses.field(default_factory=list)
    foreign_keys: list = dataclasses.field(default_factory=list)
    checks: list = dataclasses.field(default_factory=list)
    indexes: list = dataclasses.field(default_factory=list)
    physical: dict = dataclasses.field(default_factory=dict)
    grants: list = dataclasses.field(default_factory=list)
    renamed_from: object = None
    original_file_path: object = None


@dataclasses.dataclass
class _Manifest:
    metadata: dict = dataclasses.field(default_factory=dict)
    project_name: object = None
    target_name: object = None
    adapter_type: object = None
    defaults: dict = dataclasses.field(default_factory=dict)
    nodes: dict = dataclasses.field(default_factory=dict)


def _fallback_manifest(d):
    nodes = {}
    for uid, n in d["nodes"].items():
        n = dict(n)
        n["columns"] = [_Column(**c) for c in n["columns"]]
        n["primary_key"] = _KeyConstraint(**n["primary_key"]) if n["primary_key"] else None
        n["unique_keys"] = [_KeyConstraint(**k) for k in n["unique_keys"]]
        n["foreign_keys"] = [_ForeignKey(**k) for k in n["foreign_keys"]]
        n["checks"] = [_Check(**k) for k in n["checks"]]
        nodes[uid] = _Node(**n)
    return _Manifest(
        metadata=d["metadata"], project_name=d["project_name"],
        target_name=d["target_name"], adapter_type=d["adapter_type"],
        defaults=d["defaults"], nodes=nodes,
    )


@dataclasses.dataclass
class _Capabilities:
    dialect: str = "ansi"
    modes: dict = dataclasses.field(default_factory=lambda: {
        k: ["native"] for k in ("primary_key", "unique", "foreign_key", "check")})
    defaults: dict = dataclasses.field(default_factory=lambda: {
        k: "native" for k in ("primary_key", "unique", "foreign_key", "check")})
    inline: dict = dataclasses.field(default_factory=lambda: {
        k: True for k in ("primary_key", "unique", "foreign_key", "check")})
    alter_add: dict = dataclasses.field(default_factory=lambda: {
        k: True for k in ("primary_key", "unique", "foreign_key", "check")})
    fk_actions: bool = True
    transactional_ddl: bool = True
    indexes: bool = True
    identity: bool = True
    comments: bool = True
    grants: bool = True
    rename_column: bool = True
    rename_table: bool = True
    alter_type: bool = True
    constraint_names: bool = True
    drop_constraint: bool = True
    index_blocks_alter: bool = False
    max_identifier_length: int = 63


class _FallbackDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'
    RESERVED = {"select", "from", "where", "table", "order", "group", "user"}

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self.capabilities = _Capabilities()
        self._manifest = None

    def bind(self, manifest):
        self._manifest = manifest
        return self

    def quote_identifier(self, name):
        if (not self.quoting and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name)
                and name.lower() not in self.RESERVED):
            return name
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

    def relation(self, node):
        parts = []
        if getattr(node, "database", None):
            parts.append(node.database)
        parts.append(node.schema)
        parts.append(node.name)
        return ".".join(self.quote_identifier(p) for p in parts)

    def string_literal(self, value):
        return "'" + str(value).replace("'", "''") + "'"

    def accepted_value_checks(self, node):
        return []

    def _ref(self, uid):
        if self._manifest is None or uid not in self._manifest.nodes:
            raise ValueError(uid)
        return self.relation(self._manifest.nodes[uid])

    def integrity_query(self, n, kind, k):
        rel = self.relation(n)
        q = self.quote_identifier
        if kind in ("primary_key", "unique"):
            cols = ", ".join(q(c) for c in k.columns)
            notnull = " AND ".join(q(c) + " IS NOT NULL" for c in k.columns)
            sql = ("SELECT " + cols + ", COUNT(*) AS dmt_count FROM " + rel + " WHERE "
                   + notnull + " GROUP BY " + cols + " HAVING COUNT(*) > 1")
            if kind == "primary_key":
                anynull = " OR ".join(q(c) + " IS NULL" for c in k.columns)
                sql += " UNION ALL SELECT " + cols + ", 1 FROM " + rel + " WHERE " + anynull
            return sql
        if kind == "foreign_key":
            ref = self._ref(k.ref_unique_id)
            cols = ", ".join("c." + q(c) for c in k.columns)
            notnull = " AND ".join("c." + q(c) + " IS NOT NULL" for c in k.columns)
            join = " AND ".join("p." + q(rc) + " = c." + q(c)
                                for c, rc in zip(k.columns, k.referenced_columns))
            return ("SELECT " + cols + " FROM " + rel + " c WHERE " + notnull
                    + " AND NOT EXISTS (SELECT 1 FROM " + ref + " p WHERE " + join + ")")
        if kind == "check":
            return "SELECT * FROM " + rel + " WHERE NOT (" + k.expression + ")"
        if kind == "not_null":
            name = k.name if hasattr(k, "name") else k
            return "SELECT * FROM " + rel + " WHERE " + q(name) + " IS NULL"
        raise ValueError(kind)

    def count_query(self, sql):
        return "SELECT COUNT(*) AS dmt_count FROM (" + sql + ") dmt_c"

    def limit_query(self, sql, n):
        return "SELECT * FROM (" + sql + ") dmt_s LIMIT " + str(n)

    def mode_suffix(self, kind, mode):
        return "" if mode == "native" else " NOT ENFORCED"


# ---------------------------------------------------------------------------


def _column(name, type_text, nullable=True):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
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


def _manifest_dict(metadata):
    customer = _node(
        "customer",
        [_column("customer_id", "bigint", False), _column("email", "string")],
        {"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        [],
        [{"name": "ck_customer_email", "expression": "length(email) > 3",
          "enforcement": "auto"}],
    )
    orders = _node(
        "orders",
        [_column("id", "bigint", False), _column("customer_id", "bigint"),
         _column("amount", "integer")],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["customer_id"], "on_delete": "no_action",
            "on_update": "no_action", "cardinality": "many_to_one",
            "optional": False, "enforcement": "auto",
        }],
        [],
    )
    return {
        "metadata": metadata, "project_name": "shop", "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders},
    }


def _manifest():
    mt = _try_load_dependency("manifest-types")
    if mt is not None:
        return mt.manifest_from_dict(_manifest_dict(mt.new_metadata()))
    metadata = {"dmt_schema_version": 1, "dmt_version": "0.1.0a1",
                "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"}
    return _fallback_manifest(_manifest_dict(metadata))


def _dialect():
    dc = _try_load_dependency("dialect-core")
    if dc is not None:
        return dc.BaseDialect(quoting=False)
    return _FallbackDialect(quoting=False)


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
    "        - {customer_id: 1, email: 'a@example.com'}\n"
    "    expect: accepted\n"
    "  - name: orphan_order\n"
    "    description: An order whose customer does not exist\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99, amount: 5}\n"
    "    expect: caught\n"
    "    constraint: fk_orders_customer\n"
    "  - name: short_email\n"
    "    insert:\n"
    "      customer:\n"
    "        - {customer_id: 2, email: 'x'}\n"
    "    expect: rejected\n"
    "    constraint: ck_customer_email\n"
    "  - name: bad_setup\n"
    "    setup: [short_email]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 2, customer_id: 2, amount: 3}\n"
    "    expect: accepted\n"
)


class SqliteConnection:
    def __init__(self, adapter_type="duckdb", fail_begin_once=False):
        self.adapter_type = adapter_type
        self.calls = []
        self._fail_begin_once = fail_begin_once
        self._failed = False
        self._db = sqlite3.connect(":memory:", isolation_level=None)
        self._db.execute("ATTACH DATABASE ':memory:' AS core")
        self._db.execute(
            "CREATE TABLE core.customer (customer_id BIGINT NOT NULL PRIMARY KEY, "
            "email VARCHAR CHECK (length(email) > 3))"
        )
        self._db.execute(
            "CREATE TABLE core.orders (id BIGINT NOT NULL PRIMARY KEY, "
            "customer_id BIGINT, amount INTEGER)"
        )

    def execute(self, sql, params=None):
        self.calls.append("execute")
        self._db.execute(sql, list(params or []))

    def query(self, sql, params=None):
        self.calls.append("query")
        cur = self._db.execute(sql, list(params or []))
        names = [d[0].lower() for d in (cur.description or [])]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def begin(self):
        self.calls.append("begin")
        if self._fail_begin_once and not self._failed:
            self._failed = True
            raise RuntimeError("boom")
        if not self._db.in_transaction:
            self._db.execute("BEGIN")

    def rollback(self):
        self.calls.append("rollback")
        if self._db.in_transaction:
            self._db.execute("ROLLBACK")


class RecordingConnection:
    def __init__(self, adapter_type):
        self.adapter_type = adapter_type
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append("execute")

    def query(self, sql, params=None):
        self.calls.append("query")
        return []

    def begin(self):
        self.calls.append("begin")

    def rollback(self):
        self.calls.append("rollback")


@pytest.fixture
def setup(tmp_path):
    project = tmp_path / "project"
    (project / "fixtures").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "fixtures" / "shop.yml").write_text(FIXTURE_YAML)
    manifest = _manifest()
    fixtures = constraint_fixtures.load_fixtures(str(project), ["fixtures"], manifest)
    by_name = {field(f, "name"): f for f in fixtures}
    return manifest, fixtures, by_name


def _results_by_name(run):
    return {field(r, "name"): r for r in field(run, "results")}


def test_rejected_setup_fixture_is_error(setup):
    manifest, fixtures, by_name = setup
    conn = SqliteConnection()
    run = constraint_fixtures.run_fixtures(fixtures, manifest, MODES, conn, _dialect())
    results = _results_by_name(run)
    bad = results["bad_setup"]
    assert field(bad, "status") == "error"
    assert field(bad, "outcome") is None
    assert field(bad, "message").startswith("setup fixture short_email was rejected: ")


def test_bigquery_connection_is_error_without_any_call(setup):
    manifest, fixtures, by_name = setup
    conn = RecordingConnection("bigquery")
    run = constraint_fixtures.run_fixtures(
        [by_name["one_customer"]], manifest, MODES, conn, _dialect(),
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


def test_exception_in_begin_is_error_and_run_continues(setup):
    manifest, fixtures, by_name = setup
    conn = SqliteConnection(fail_begin_once=True)
    run = constraint_fixtures.run_fixtures(
        [by_name["orphan_order"], by_name["one_customer"]], manifest, MODES, conn,
        _dialect(),
    )
    results = _results_by_name(run)
    orphan = results["orphan_order"]
    assert field(orphan, "status") == "error"
    assert field(orphan, "outcome") is None
    assert field(orphan, "message") == "boom"

    begins = [i for i, c in enumerate(conn.calls) if c == "begin"]
    assert begins, conn.calls
    first = begins[0]
    end = begins[1] if len(begins) > 1 else len(conn.calls)
    assert "rollback" in conn.calls[first + 1:end], conn.calls

    assert field(results["one_customer"], "status") == "pass"