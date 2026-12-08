# hotdocs-criterion: sha256:e1d7dbe6ddae16ece9aa61958c26a11afe0c0d4fc5b7eeab95b89c590ffe1767
"""AC-PLAN-001: plan validates physical options and resolves enforcement per entity,
raising PlanError with every message prefixed by the entity unique id."""

import importlib.util
import sys
from pathlib import Path

import pytest

import migration_planner


DEPENDENCIES = ["manifest-types", "dialect-core", "diff-engine", "dependency-graph"]


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_package(init_path, module_name):
    spec = importlib.util.spec_from_file_location(
        module_name, init_path, submodule_search_locations=[str(Path(init_path).parent)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dep_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    if flat.is_file():
        return flat, False
    if pkg.is_file():
        return pkg, True
    return None, False


def _candidate_gens():
    starts = [
        Path(migration_planner.__file__).resolve(),
        Path(__file__).resolve(),
        Path.cwd().resolve(),
    ]
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            cands = []
            if p.name == "gen":
                cands.append(p)
            if (p / "gen").is_dir():
                cands.append(p / "gen")
            for c in cands:
                if c not in seen:
                    seen.append(c)
    return seen


def _real_gen():
    for gen in _candidate_gens():
        if all(_dep_path(gen, slug)[0] is not None for slug in DEPENDENCIES):
            return gen
    return None


def _load_dep(gen, slug):
    module_name = slug.replace("-", "_")
    path, is_pkg = _dep_path(gen, slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    if is_pkg:
        return _load_package(str(path), module_name)
    return load_module(str(path), module_name)


# ---------------------------------------------------------------- fake sources

FAKE_MANIFEST_TYPES = '''
import hashlib
import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone


class ManifestFormatError(ValueError):
    pass


@dataclass(eq=True)
class Check:
    name: str = None
    expression: str = None
    enforcement: str = "auto"


@dataclass(eq=True)
class Column:
    name: str = None
    type: str = None
    nullable: bool = True
    default: object = None
    identity: bool = False
    description: str = ""
    classification: object = None
    tags: list = field(default_factory=list)
    accepted_values: object = None
    meta: dict = field(default_factory=dict)
    renamed_from: object = None


@dataclass(eq=True)
class KeyConstraint:
    name: str = None
    columns: list = field(default_factory=list)
    enforcement: str = "auto"


@dataclass(eq=True)
class ForeignKey:
    name: str = None
    columns: list = field(default_factory=list)
    ref_unique_id: str = None
    referenced_columns: list = field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass(eq=True)
class Index:
    name: str = None
    columns: list = field(default_factory=list)
    unique: bool = False


@dataclass(eq=True)
class Grant:
    privilege: str = None
    to: list = field(default_factory=list)


@dataclass(eq=True)
class Node:
    unique_id: str = None
    resource_type: str = None
    package: str = None
    name: str = None
    database: str = None
    schema: str = None
    source_name: str = None
    description: str = ""
    subject_area: str = None
    tags: list = field(default_factory=list)
    owner: str = None
    meta: dict = field(default_factory=dict)
    columns: list = field(default_factory=list)
    primary_key: object = None
    unique_keys: list = field(default_factory=list)
    foreign_keys: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    indexes: list = field(default_factory=list)
    physical: dict = field(default_factory=dict)
    grants: list = field(default_factory=list)
    renamed_from: str = None
    original_file_path: str = None


@dataclass(eq=True)
class Manifest:
    metadata: dict = field(default_factory=dict)
    project_name: str = None
    target_name: str = None
    adapter_type: str = None
    defaults: dict = field(default_factory=dict)
    nodes: dict = field(default_factory=dict)


def _node_from_dict(d):
    d = dict(d)
    d["columns"] = [Column(**c) for c in d.get("columns") or []]
    pk = d.get("primary_key")
    d["primary_key"] = KeyConstraint(**pk) if pk is not None else None
    d["unique_keys"] = [KeyConstraint(**k) for k in d.get("unique_keys") or []]
    d["foreign_keys"] = [ForeignKey(**k) for k in d.get("foreign_keys") or []]
    d["checks"] = [Check(**k) for k in d.get("checks") or []]
    d["indexes"] = [Index(**k) for k in d.get("indexes") or []]
    d["grants"] = [Grant(**k) for k in d.get("grants") or []]
    return Node(**d)


def manifest_from_dict(d):
    if not isinstance(d, dict):
        raise ManifestFormatError("manifest must be an object")
    nodes = {}
    for uid, n in (d.get("nodes") or {}).items():
        nodes[uid] = _node_from_dict(n)
    return Manifest(
        metadata=dict(d.get("metadata") or {}),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=dict(d.get("defaults") or {}),
        nodes=nodes,
    )


def manifest_to_dict(m):
    return asdict(m)


def write_manifest(m, path):
    with open(path, "w") as fh:
        json.dump(manifest_to_dict(m), fh, indent=2)


def read_manifest(path):
    with open(path) as fh:
        return manifest_from_dict(json.load(fh))


def node_checksum(n):
    return hashlib.sha256(json.dumps(asdict(n), sort_keys=True).encode()).hexdigest()


def relation_key(n):
    parts = [p for p in [n.database, n.schema, n.name] if p]
    return ".".join(parts).lower()


def dmt_version():
    return "0.1.0"


def new_metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }
'''

FAKE_DIALECT_CORE_BODY = '''
import re
from dataclasses import dataclass, field


class EnforcementError(ValueError):
    pass


class UnsupportedOperation(ValueError):
    pass


def _log(line):
    with open(LOG_PATH, "a") as fh:
        fh.write(line + "\\n")


def _get(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def sql_string(value):
    return "'" + str(value).replace("'", "''") + "'"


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
    max_identifier_length: int = 63


@dataclass
class ResolvedEnforcement:
    modes: dict = field(default_factory=dict)
    kinds: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)


def accepted_value_checks(node, *, literal=sql_string):
    result = []
    for c in _get(node, "columns", []) or []:
        values = _get(c, "accepted_values")
        if values:
            name = "ck_" + str(_get(node, "name")) + "_" + str(_get(c, "name")) + "_accepted"
            expr = str(_get(c, "name")) + " IN (" + ", ".join(literal(str(v)) for v in values) + ")"
            result.append({"name": name, "expression": expr, "enforcement": "auto"})
    return result


def resolve_enforcement(node, capabilities, *, strict=False):
    _log("resolve_enforcement " + str(_get(node, "unique_id")) + " strict=" + str(bool(strict)))
    items = []
    pk = _get(node, "primary_key")
    if pk is not None:
        items.append(("primary_key", pk))
    for k in _get(node, "unique_keys", []) or []:
        items.append(("unique", k))
    for k in _get(node, "foreign_keys", []) or []:
        items.append(("foreign_key", k))
    for k in _get(node, "checks", []) or []:
        items.append(("check", k))
    for k in accepted_value_checks(node):
        items.append(("check", k))
    modes = {}
    kinds = {}
    errors = []
    for kind, k in items:
        name = _get(k, "name")
        requested = _get(k, "enforcement") or "auto"
        if requested == "auto":
            mode = capabilities.defaults[kind]
        elif requested == "test":
            mode = "test"
        elif requested in capabilities.modes[kind]:
            mode = requested
        else:
            errors.append("constraint " + str(name) + ": " + kind + " enforcement " + requested
                          + " is not supported by " + capabilities.dialect)
            mode = "test"
        if strict and mode != "native":
            errors.append("constraint " + str(name) + " resolves to " + mode
                          + " enforcement but strict_constraints is true")
        modes[name] = mode
        kinds[name] = kind
    return ResolvedEnforcement(modes=modes, kinds=kinds, errors=errors)


RESERVED = {"select", "from", "where", "table", "order", "group", "user"}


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
        if not options:
            return []
        return ["unknown physical option " + str(k) for k in options]

    def accepted_value_checks(self, n):
        return accepted_value_checks(n, literal=self.string_literal)

    def string_literal(self, value):
        return sql_string(value)

    def quote_identifier(self, name):
        if (not self.quoting and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name)
                and name.lower() not in RESERVED):
            return name
        return self.quote_open + name.replace(self.quote_close, self.quote_close * 2) + self.quote_close

    def relation(self, node):
        parts = [p for p in [_get(node, "database"), _get(node, "schema"), _get(node, "name")] if p]
        return ".".join(self.quote_identifier(p) for p in parts)

    def render_type(self, type_text):
        return str(type_text).upper()

    def normalize_physical(self, text):
        t = re.sub(r"\\s+", " ", str(text).upper()).strip()
        return re.sub(r"\\s*([(),])\\s*", r"\\1", t)

    def mode_suffix(self, kind, mode):
        return "" if mode == "native" else " NOT ENFORCED"

    def table_options(self, node):
        return ""

    def create_schema(self, schema, database=None):
        prefix = self.quote_identifier(database) + "." if database else ""
        return ["CREATE SCHEMA IF NOT EXISTS " + prefix + self.quote_identifier(schema)]

    def column_definition(self, c):
        text = self.quote_identifier(_get(c, "name")) + " " + self.render_type(_get(c, "type"))
        if not _get(c, "nullable", True):
            text += " NOT NULL"
        return text

    def create_table(self, n, modes, *, foreign_keys=True, indexes=True):
        items = [self.column_definition(c) for c in _get(n, "columns", []) or []]
        return ["CREATE TABLE " + self.relation(n) + " (\\n  " + ",\\n  ".join(items) + "\\n)"]

    def drop_table(self, n):
        return ["DROP TABLE " + self.relation(n)]
'''

FAKE_DIFF_ENGINE = '''
from dataclasses import dataclass, field


@dataclass
class Change:
    kind: str = None
    unique_id: str = None
    relation_key: str = None
    classification: str = None
    column: str = None
    constraint: str = None
    constraint_kind: str = None
    detail: dict = field(default_factory=dict)
    message: str = None


@dataclass
class ChangeSet:
    changes: list = field(default_factory=list)
    unmanaged: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    return ChangeSet(changes=[], unmanaged=[], warnings=[])
'''

FAKE_DEPENDENCY_GRAPH = '''
class GraphError(ValueError):
    pass


def _get(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _check(manifest, unique_id):
    if unique_id not in manifest.nodes:
        raise GraphError("unknown node " + str(unique_id))


def parents(manifest, unique_id):
    _check(manifest, unique_id)
    node = manifest.nodes[unique_id]
    out = []
    for fk in _get(node, "foreign_keys", []) or []:
        ref = _get(fk, "ref_unique_id")
        if ref in manifest.nodes and ref != unique_id and ref not in out:
            out.append(ref)
    return out


def children(manifest, unique_id):
    _check(manifest, unique_id)
    return [uid for uid in manifest.nodes if uid != unique_id and unique_id in parents(manifest, uid)]


def deploy_order(manifest):
    order = []
    remaining = sorted(manifest.nodes)
    while remaining:
        progressed = False
        for uid in list(remaining):
            if all(p in order for p in parents(manifest, uid)):
                order.append(uid)
                remaining.remove(uid)
                progressed = True
        if not progressed:
            order.extend(remaining)
            break
    return order


def cyclic_foreign_keys(manifest):
    return []


def neighborhood(manifest, unique_ids, *, up=0, down=0):
    for uid in unique_ids:
        _check(manifest, uid)
    return list(unique_ids)
'''


@pytest.fixture
def env(tmp_path):
    gen = _real_gen()
    if gen is not None:
        manifest_types = _load_dep(gen, "manifest-types")
        dialect_core = _load_dep(gen, "dialect-core")
        return manifest_types, dialect_core, str(gen.parent), None

    repo_root = tmp_path / "repo"
    log_path = tmp_path / "calls.log"
    sources = {
        "manifest-types": FAKE_MANIFEST_TYPES,
        "dialect-core": "LOG_PATH = " + repr(str(log_path)) + "\n" + FAKE_DIALECT_CORE_BODY,
        "diff-engine": FAKE_DIFF_ENGINE,
        "dependency-graph": FAKE_DEPENDENCY_GRAPH,
    }
    for slug, source in sources.items():
        d = repo_root / "gen" / slug
        d.mkdir(parents=True)
        (d / (slug.replace("-", "_") + ".py")).write_text(source)
    gen = repo_root / "gen"
    manifest_types = load_module(str(gen / "manifest-types" / "manifest_types.py"), "manifest_types")
    dialect_core = load_module(str(gen / "dialect-core" / "dialect_core.py"), "dialect_core")
    load_module(str(gen / "diff-engine" / "diff_engine.py"), "diff_engine")
    load_module(str(gen / "dependency-graph" / "dependency_graph.py"), "dependency_graph")
    return manifest_types, dialect_core, str(repo_root), log_path


def _node(name, *, physical=None, checks=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "id",
                "type": "integer",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            }
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": checks or [],
        "indexes": [],
        "physical": physical or {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest(manifest_types, nodes, project_name="shop"):
    return manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def _messages(err):
    msgs = getattr(err, "messages", None)
    assert isinstance(msgs, list) and msgs, "PlanError.messages must be a non-empty list"
    return msgs


def _log_lines(log_path):
    if log_path is None or not Path(log_path).is_file():
        return []
    return Path(log_path).read_text().splitlines()


def test_unknown_physical_option_raises_plan_error_prefixed_with_unique_id(env):
    manifest_types, dialect_core, repo_root, log_path = env
    manifest = _manifest(manifest_types, [_node("u", physical={"ansi": {"x": 1}})])
    catalog = _manifest(manifest_types, [], project_name=None)
    dialect = dialect_core.BaseDialect()
    assert field(dialect, "name") == "ansi"

    with pytest.raises(migration_planner.PlanError) as info:
        migration_planner.plan(manifest, catalog, dialect, repo_root=repo_root)

    err = info.value
    assert str(err).startswith("entity.shop.u")
    msgs = _messages(err)
    assert all(str(m).startswith("entity.shop.u") for m in msgs)
    assert any("unknown physical option x" in str(m) for m in msgs)
    assert "unknown physical option x" in str(err)
    if log_path is not None:
        assert any(line.startswith("validate_physical") for line in _log_lines(log_path))


def test_strict_plan_raises_plan_error_mentioning_strict_constraints(env):
    manifest_types, dialect_core, repo_root, log_path = env
    check = {"name": "ck_s_1", "expression": "id >= 0", "enforcement": "test"}
    manifest = _manifest(manifest_types, [_node("s", checks=[check])])
    catalog = _manifest(manifest_types, [], project_name=None)
    dialect = dialect_core.BaseDialect()

    with pytest.raises(migration_planner.PlanError) as info:
        migration_planner.plan(manifest, catalog, dialect, strict=True, repo_root=repo_root)

    err = info.value
    msgs = _messages(err)
    assert all(str(m).startswith("entity.shop.s") for m in msgs)
    assert any("strict_constraints" in str(m) for m in msgs)
    assert "strict_constraints" in str(err)
    if log_path is not None:
        assert any(
            line.startswith("resolve_enforcement entity.shop.s strict=True")
            for line in _log_lines(log_path)
        )