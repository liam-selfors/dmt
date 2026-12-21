# hotdocs-criterion: sha256:e92e8cb0cf53b5a8947d4e167070d2cc48193e4000015e55041fd553913e091b
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MANIFEST_TYPES_SRC = '''
import dataclasses
import json
from dataclasses import dataclass, field
from typing import Any, Optional


class ManifestFormatError(ValueError):
    pass


@dataclass(eq=True)
class Check:
    name: Optional[str] = None
    expression: Optional[str] = None
    enforcement: str = "auto"


@dataclass(eq=True)
class Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = field(default_factory=list)
    accepted_values: Any = None
    meta: dict = field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclass(eq=True)
class ForeignKey:
    name: Optional[str] = None
    columns: list = field(default_factory=list)
    ref_unique_id: Optional[str] = None
    referenced_columns: list = field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass(eq=True)
class Grant:
    privilege: Optional[str] = None
    to: list = field(default_factory=list)


@dataclass(eq=True)
class Index:
    name: Optional[str] = None
    columns: list = field(default_factory=list)
    unique: bool = False


@dataclass(eq=True)
class KeyConstraint:
    name: Optional[str] = None
    columns: list = field(default_factory=list)
    enforcement: str = "auto"


@dataclass(eq=True)
class Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Optional[str] = None
    tags: list = field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = field(default_factory=dict)
    columns: list = field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = field(default_factory=list)
    foreign_keys: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    indexes: list = field(default_factory=list)
    physical: dict = field(default_factory=dict)
    grants: list = field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclass(eq=True)
class Manifest:
    metadata: dict = field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = field(default_factory=dict)
    nodes: dict = field(default_factory=dict)


def dmt_version():
    return "0.0.0"


def new_metadata():
    return {"dmt_schema_version": 1, "dmt_version": dmt_version(),
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "fake"}


def manifest_to_dict(m):
    return dataclasses.asdict(m)


def _node_from_dict(d):
    d = dict(d)
    d["columns"] = [Column(**c) for c in d.get("columns", [])]
    pk = d.get("primary_key")
    d["primary_key"] = KeyConstraint(**pk) if pk else None
    d["unique_keys"] = [KeyConstraint(**k) for k in d.get("unique_keys", [])]
    d["foreign_keys"] = [ForeignKey(**k) for k in d.get("foreign_keys", [])]
    d["checks"] = [Check(**k) for k in d.get("checks", [])]
    d["indexes"] = [Index(**k) for k in d.get("indexes", [])]
    d["grants"] = [Grant(**k) for k in d.get("grants", [])]
    return Node(**d)


def manifest_from_dict(d):
    d = dict(d)
    d["nodes"] = {k: _node_from_dict(v) for k, v in d.get("nodes", {}).items()}
    return Manifest(**d)


def write_manifest(m, path):
    with open(path, "w") as f:
        json.dump(manifest_to_dict(m), f)


def read_manifest(path):
    with open(path) as f:
        return manifest_from_dict(json.load(f))


def node_checksum(n):
    import hashlib
    return hashlib.sha256(json.dumps(dataclasses.asdict(n), sort_keys=True, default=str).encode()).hexdigest()


def relation_key(n):
    parts = [n.database, n.schema, n.name] if n.database else [n.schema, n.name]
    return ".".join(parts)
'''


DIALECT_CORE_SRC_BODY = '''
import re
from dataclasses import dataclass, field
from typing import Any


def _log(line):
    with open(LOG_PATH, "a") as f:
        f.write(line + "\\n")


class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


KINDS = ["primary_key", "unique", "foreign_key", "check"]


@dataclass
class Capabilities:
    dialect: str = "ansi"
    modes: dict = field(default_factory=lambda: {k: ["native"] for k in KINDS})
    defaults: dict = field(default_factory=lambda: {k: "native" for k in KINDS})
    inline: dict = field(default_factory=lambda: {k: True for k in KINDS})
    alter_add: dict = field(default_factory=lambda: {k: True for k in KINDS})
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
    not_valid: bool = False
    max_identifier_length: int = 63


@dataclass
class ResolvedEnforcement:
    modes: dict = field(default_factory=dict)
    kinds: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)


def sql_string(value):
    return "'" + str(value).replace("'", "''") + "'"


def accepted_value_checks(node, *, literal=sql_string):
    out = []
    for c in node.columns or []:
        if c.accepted_values:
            vals = ", ".join(literal(v) if isinstance(v, str) else str(v) for v in c.accepted_values)
            out.append({"name": "ck_" + node.name + "_" + c.name + "_accepted",
                        "expression": c.name + " IN (" + vals + ")",
                        "enforcement": "auto"})
    return out


def _g(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def resolve_enforcement(node, capabilities, *, strict=False):
    _log("resolve_enforcement " + str(node.unique_id) + " strict=" + repr(bool(strict)))
    res = ResolvedEnforcement()
    items = []
    if node.primary_key is not None:
        items.append(("primary_key", node.primary_key))
    for k in node.unique_keys or []:
        items.append(("unique", k))
    for k in node.foreign_keys or []:
        items.append(("foreign_key", k))
    for k in node.checks or []:
        items.append(("check", k))
    for k in accepted_value_checks(node):
        items.append(("check", k))
    for kind, k in items:
        name = _g(k, "name")
        enf = _g(k, "enforcement")
        if enf == "auto":
            mode = capabilities.defaults[kind]
        elif enf == "test" or enf in capabilities.modes[kind]:
            mode = enf
        else:
            res.errors.append(kind + " " + name + ": " + capabilities.dialect + " does not support " + enf)
            mode = "test"
        if strict and mode != "native":
            res.errors.append(kind + " " + name + ": enforcement " + mode + " is not allowed with strict_constraints")
        res.modes[name] = mode
        res.kinds[name] = kind
    return res


RESERVED = {"SELECT", "FROM", "WHERE", "TABLE", "ORDER", "GROUP", "USER"}


class BaseDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}

    def __init__(self, *, quoting=False):
        self.quoting = quoting
        self.capabilities = Capabilities()
        self.manifest = None

    def bind(self, manifest):
        self.manifest = manifest
        return self

    def validate_physical(self, options):
        _log("validate_physical " + repr(sorted((options or {}).keys())))
        return ["unknown physical option " + str(k) for k in (options or {})]

    def quote_identifier(self, name):
        if not self.quoting and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name) and name.upper() not in RESERVED:
            return name
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

    def relation(self, node):
        parts = ([node.database] if node.database else []) + [node.schema, node.name]
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        return type_text.upper()

    def normalize_physical(self, text):
        return " ".join(text.upper().split())

    def logical_type(self, physical):
        return physical.lower()

    def string_literal(self, value):
        return sql_string(value)

    def render_default(self, text):
        return text

    def normalize_default(self, raw):
        return None if raw is None else raw.strip()

    def identity_clause(self, column):
        return "GENERATED BY DEFAULT AS IDENTITY"

    def mode_suffix(self, kind, mode):
        return " NOT ENFORCED" if mode == "informational" else ""

    def table_options(self, node):
        return ""

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal)

    def create_schema(self, schema, database=None):
        pre = (self.quote_identifier(database) + ".") if database else ""
        return ["CREATE SCHEMA IF NOT EXISTS " + pre + self.quote_identifier(schema)]

    def column_definition(self, c):
        s = self.quote_identifier(c.name) + " " + self.render_type(c.type)
        if not c.nullable:
            s += " NOT NULL"
        return s

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        cols = ",\\n".join("  " + self.column_definition(c) for c in n.columns)
        return ["CREATE TABLE " + self.relation(n) + " (\\n" + cols + "\\n)"]

    def drop_table(self, n):
        return ["DROP TABLE " + self.relation(n)]

    def rename_table(self, n, new_name):
        return ["ALTER TABLE " + self.relation(n) + " RENAME TO " + new_name]

    def add_column(self, n, c):
        return ["ALTER TABLE " + self.relation(n) + " ADD COLUMN " + self.column_definition(c)]

    def drop_column(self, n, name):
        return ["ALTER TABLE " + self.relation(n) + " DROP COLUMN " + name]

    def rename_column(self, n, old, new):
        return ["ALTER TABLE " + self.relation(n) + " RENAME COLUMN " + old + " TO " + new]

    def alter_column_type(self, n, c, *, old=None):
        return ["ALTER TABLE " + self.relation(n) + " ALTER COLUMN " + c.name + " SET DATA TYPE " + self.render_type(c.type)]

    def alter_column_nullable(self, n, c):
        return ["ALTER TABLE " + self.relation(n) + " ALTER COLUMN " + c.name + (" DROP NOT NULL" if c.nullable else " SET NOT NULL")]

    def alter_column_default(self, n, c):
        return ["ALTER TABLE " + self.relation(n) + " ALTER COLUMN " + c.name + " DROP DEFAULT"]

    def constraint_body(self, kind, k, mode="native"):
        return "CHECK (" + str(_g(k, "expression")) + ")" if kind == "check" else kind.upper()

    def add_constraint(self, n, kind, k, m, *, not_valid=False):
        s = "ALTER TABLE " + self.relation(n) + " ADD CONSTRAINT " + _g(k, "name") + " " + self.constraint_body(kind, k, m) + self.mode_suffix(kind, m)
        return [s + (" NOT VALID" if not_valid else "")]

    def validate_constraint(self, n, kind, name):
        return ["ALTER TABLE " + self.relation(n) + " VALIDATE CONSTRAINT " + name]

    def drop_constraint(self, n, kind, name):
        return ["ALTER TABLE " + self.relation(n) + " DROP CONSTRAINT " + name]

    def add_constraint_warning(self, n, kind, k, m):
        return None

    def create_index(self, n, i):
        return ["CREATE INDEX " + i.name + " ON " + self.relation(n) + " (" + ", ".join(i.columns) + ")"]

    def drop_index(self, n, name):
        return ["DROP INDEX " + n.schema + "." + name]

    def comment_table(self, n):
        return []

    def comment_column(self, n, c):
        return []

    def grant(self, n, g):
        return []

    def revoke(self, n, g):
        return []

    def rebuild_table(self, old, new, modes):
        return []

    def introspection_queries(self, schemas, database=None):
        return {}

    def build_catalog(self, rows):
        raise NotImplementedError

    def integrity_query(self, n, kind, k):
        return "SELECT 1"

    def count_query(self, sql):
        return "SELECT COUNT(*) AS dmt_count FROM (" + sql + ") dmt_c"

    def limit_query(self, sql, n):
        return "SELECT * FROM (" + sql + ") dmt_s LIMIT " + str(n)
'''


DIFF_ENGINE_SRC = '''
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Change:
    kind: Optional[str] = None
    unique_id: Optional[str] = None
    relation_key: Optional[str] = None
    classification: Optional[str] = None
    column: Optional[str] = None
    constraint: Optional[str] = None
    constraint_kind: Optional[str] = None
    detail: dict = field(default_factory=dict)
    message: Optional[str] = None


@dataclass
class ChangeSet:
    changes: list = field(default_factory=list)
    unmanaged: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    return ChangeSet(changes=[], unmanaged=[], warnings=[])
'''


DEPENDENCY_GRAPH_SRC = '''
class GraphError(ValueError):
    pass


def _check(manifest, uid):
    if uid not in manifest.nodes:
        raise GraphError(uid)


def parents(manifest, unique_id):
    _check(manifest, unique_id)
    out = []
    for fk in manifest.nodes[unique_id].foreign_keys or []:
        r = fk.ref_unique_id
        if r in manifest.nodes and r != unique_id and r not in out:
            out.append(r)
    return out


def children(manifest, unique_id):
    _check(manifest, unique_id)
    return [u for u in manifest.nodes if u != unique_id and unique_id in parents(manifest, u)]


def deploy_order(manifest):
    return sorted(manifest.nodes)


def cyclic_foreign_keys(manifest):
    return []


def neighborhood(manifest, unique_ids, *, up=0, down=0):
    for u in unique_ids:
        _check(manifest, u)
    return list(unique_ids)
'''


@pytest.fixture
def env(tmp_path):
    repo_root = tmp_path / "repo"
    gen = repo_root / "gen"
    log_path = tmp_path / "calls.log"
    log_path.write_text("")
    files = {
        "manifest-types": MANIFEST_TYPES_SRC,
        "dialect-core": "LOG_PATH = " + repr(str(log_path)) + "\n" + DIALECT_CORE_SRC_BODY,
        "diff-engine": DIFF_ENGINE_SRC,
        "dependency-graph": DEPENDENCY_GRAPH_SRC,
    }
    paths = {}
    for slug, src in files.items():
        module_name = slug.replace("-", "_")
        d = gen / slug
        d.mkdir(parents=True)
        p = d / (module_name + ".py")
        p.write_text(src)
        paths[slug] = p
    mt = load_module(str(paths["manifest-types"]), "manifest_types")
    dc = load_module(str(paths["dialect-core"]), "dialect_core")
    load_module(str(paths["diff-engine"]), "diff_engine")
    load_module(str(paths["dependency-graph"]), "dependency_graph")
    return mt, dc, str(repo_root), log_path


def _node(mt, name, *, physical=None, checks=None):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[mt.Column(name="id", type="integer", nullable=False)],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=list(checks or []),
        indexes=[],
        physical=dict(physical or {}),
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt, nodes, *, project_name="shop"):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def _messages(exc):
    msgs = getattr(exc, "messages", None)
    if msgs is None:
        msgs = str(exc).split("\n")
    return list(msgs)


def test_unknown_physical_option_raises_plan_error_prefixed_with_unique_id(env):
    mt, dc, repo_root, log_path = env
    dialect = dc.BaseDialect()
    assert dialect.name == "ansi"
    manifest = _manifest(mt, [_node(mt, "u", physical={"ansi": {"x": 1}})])
    catalog = _manifest(mt, [], project_name=None)

    with pytest.raises(migration_planner.PlanError) as info:
        migration_planner.plan(manifest, catalog, dialect, repo_root=repo_root)

    log = log_path.read_text()
    assert "validate_physical ['x']" in log, log

    msgs = _messages(info.value)
    assert msgs, "PlanError carries no messages"
    matching = [m for m in msgs if "unknown physical option x" in m]
    assert matching, msgs
    assert all(m.startswith("entity.shop.u") for m in matching), matching
    assert str(info.value).startswith("entity.shop.u")
    assert "unknown physical option x" in str(info.value)


def test_strict_plan_with_test_enforced_check_raises_plan_error(env):
    mt, dc, repo_root, log_path = env
    dialect = dc.BaseDialect()
    check = mt.Check(name="ck_v_1", expression="id >= 0", enforcement="test")
    manifest = _manifest(mt, [_node(mt, "v", checks=[check])])
    catalog = _manifest(mt, [], project_name=None)

    with pytest.raises(migration_planner.PlanError) as info:
        migration_planner.plan(manifest, catalog, dialect, strict=True, repo_root=repo_root)

    log = log_path.read_text()
    assert "resolve_enforcement entity.shop.v strict=True" in log, log

    msgs = _messages(info.value)
    assert any("strict_constraints" in m for m in msgs), msgs
    assert "strict_constraints" in str(info.value)
    assert all(m.startswith("entity.shop.v") for m in msgs if m), msgs