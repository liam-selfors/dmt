# hotdocs-criterion: sha256:aef2f735e36ce22d253cd95a942ce8808a8758d07f49e0b0082d397a67fc5fb2
import copy
import dataclasses
import importlib.util
import re
import sys
import types
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Optional

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    found = []
    starts = [Path(diff_engine.__file__).resolve(), Path.cwd().resolve()]
    for entry in sys.path:
        try:
            starts.append(Path(entry or ".").resolve())
        except Exception:
            pass
    for start in starts:
        for p in [start] + list(start.parents):
            try:
                if p.name == "gen" and p.is_dir() and p not in found:
                    found.append(p)
                cand = p / "gen"
                if cand.is_dir() and cand not in found:
                    found.append(cand)
            except Exception:
                pass
    return found


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _module_from_engine(module_name, attr):
    mod = sys.modules.get(module_name)
    if mod is not None and hasattr(mod, attr):
        return mod
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType) and hasattr(value, attr):
            if getattr(value, "__name__", "").split(".")[-1] == module_name:
                return value
    for key, mod in list(sys.modules.items()):
        if key.split(".")[-1] == module_name and mod is not None and hasattr(mod, attr):
            return mod
    return None


def _load_dep(slug, attr):
    module_name = slug.replace("-", "_")
    existing = _module_from_engine(module_name, attr)
    if existing is not None:
        return existing
    path = _dep_path(slug)
    if path is None:
        return None
    try:
        return load_module(str(path), module_name)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Fallback stand-ins built to the documented shapes (used only when the real
# dependency modules cannot be located from the test).
# ---------------------------------------------------------------------------

@dataclass
class _Check:
    name: Optional[str] = None
    expression: Optional[str] = None
    enforcement: str = "auto"


@dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Optional[str] = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Optional[list] = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclass
class _Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclass
class _Manifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)


@dataclass
class _Capabilities:
    dialect: str = "ansi"
    modes: dict = dc_field(default_factory=lambda: {
        "primary_key": ["native"], "unique": ["native"],
        "foreign_key": ["native"], "check": ["native"]})
    defaults: dict = dc_field(default_factory=lambda: {
        "primary_key": "native", "unique": "native",
        "foreign_key": "native", "check": "native"})
    inline: dict = dc_field(default_factory=lambda: {
        "primary_key": True, "unique": True, "foreign_key": True, "check": True})
    alter_add: dict = dc_field(default_factory=lambda: {
        "primary_key": True, "unique": True, "foreign_key": True, "check": True})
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


_TYPES = {"integer": "INTEGER", "smallint": "SMALLINT", "bigint": "BIGINT",
          "boolean": "BOOLEAN", "date": "DATE", "string": "VARCHAR"}


class _FallbackDialect:
    variant = None
    quote_open = '"'
    quote_close = '"'
    RESERVED = set()
    physical_aliases = {}

    def __init__(self, name, constraint_names):
        self.name = name
        self.capabilities = _Capabilities(dialect=name, constraint_names=constraint_names)
        self._bound = None

    def bind(self, manifest):
        self._bound = manifest
        return self

    def quote_identifier(self, name):
        return name

    def relation(self, node):
        parts = [p for p in (node.database, node.schema, node.name) if p]
        return ".".join(parts)

    def render_type(self, type_text):
        m = re.match(r"^decimal\((\d+),(\d+)\)$", type_text)
        if m:
            return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
        return _TYPES.get(type_text, type_text.upper())

    def normalize_physical(self, text):
        t = re.sub(r"\s+", " ", text.strip().upper())
        return re.sub(r"\s*([(),])\s*", r"\1", t)

    def logical_type(self, physical):
        return self.normalize_physical(physical).lower()

    def string_literal(self, value):
        return "'" + value.replace("'", "''") + "'"

    def render_default(self, text):
        return text

    def normalize_default(self, raw):
        return None if raw is None else raw.strip()

    def mode_suffix(self, kind, mode):
        return "" if mode == "native" else " NOT ENFORCED"

    def table_options(self, node):
        return ""

    def validate_physical(self, options):
        return ["unknown physical option " + k for k in options]

    def accepted_value_checks(self, n):
        return []


class _FallbackManifestTypes:
    @staticmethod
    def new_metadata():
        return {"dmt_schema_version": 1, "dmt_version": "0.0.0",
                "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"}

    @staticmethod
    def manifest_from_dict(d):
        nodes = {}
        for uid, nd in d["nodes"].items():
            nd = dict(nd)
            nd["columns"] = [_Column(**c) for c in nd["columns"]]
            nd["checks"] = [_Check(**c) for c in nd["checks"]]
            nodes[uid] = _Node(**nd)
        return _Manifest(metadata=d["metadata"], project_name=d["project_name"],
                         target_name=d["target_name"], adapter_type=d["adapter_type"],
                         defaults=d["defaults"], nodes=nodes)


@pytest.fixture(scope="module")
def deps():
    manifest_types = _load_dep("manifest-types", "manifest_from_dict")
    dialect_core = _load_dep("dialect-core", "BaseDialect")
    if manifest_types is None:
        manifest_types = _FallbackManifestTypes
    return manifest_types, dialect_core


def _make_dialect(dialect_core, name, constraint_names):
    if dialect_core is None:
        return _FallbackDialect(name, constraint_names)

    class _Dialect(dialect_core.BaseDialect):
        pass

    _Dialect.name = name
    d = _Dialect(quoting=False)
    try:
        d.name = name
    except Exception:
        pass
    caps = d.capabilities
    if dataclasses.is_dataclass(caps):
        caps = dataclasses.replace(caps, dialect=name, constraint_names=constraint_names)
    else:
        caps = copy.deepcopy(caps)
        caps["dialect"] = name
        caps["constraint_names"] = constraint_names
    d.capabilities = caps
    return d


def _columns():
    cols = []
    for name, typ in (("a", "integer"), ("b", "integer"), ("x", "integer"),
                      ("amount", "decimal(12,2)")):
        cols.append({
            "name": name, "type": typ, "nullable": True, "default": None,
            "identity": False, "description": "", "classification": None,
            "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
        })
    return cols


def _node(unique_id, resource_type, package, checks, original_file_path):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": _columns(), "primary_key": None, "unique_keys": [],
        "foreign_keys": [],
        "checks": [{"name": n, "expression": e, "enforcement": "native"}
                   for n, e in checks],
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest(manifest_types, node, project_name, adapter_type):
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": adapter_type,
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {node["unique_id"]: node},
    })


UID = "entity.shop.t"

CASES = [
    (1, "D", ("ck_t_1", "a is null or a >= b"),
     ("t_a_check", "((a IS NULL) OR (a >= b))"), None),
    (2, "D", ("ck_t_1", "a <> 0 and b <= 24"),
     ("t_a_check", '(("A" != 0) AND (b <= 24))'), None),
    (3, "D", ("ck_t_1", "(a + b) * x > 0"),
     ("t_a_check", "((a + (b * x)) > 0)"), None),
    (4, "D", ("ck_t_1", "amount >=> 0"),
     ("t_a_check", "(AMOUNT >=> 0)"), None),
    (5, "D", ("ck_t_1", "amount >=> 0"),
     ("t_a_check", "(amount >=> 1)"), None),
    (6, "P", ("ck_t_1", "(a >= 0) AND (a <= 10)"),
     ("ck_t_1", "((a >= 0) AND (a <= 10))"), ("ck_t_1", "a >= 0 and a <= 10")),
    (7, "P", ("ck_t_1", "a >= 0 and a <= 10"),
     ("ck_t_1", "((a >= 0) AND (a < 10))"), ("ck_t_1", "a >= 0 and a < 10")),
]

CONSTRAINT_KINDS = {"add_constraint", "drop_constraint", "validate_constraint"}


def _run(deps, case):
    manifest_types, dialect_core = deps
    num, dname, desired, catalog_check, previous_check = case
    if dname == "D":
        dialect = _make_dialect(dialect_core, "duckdb", False)
        adapter = "duckdb"
    else:
        dialect = _make_dialect(dialect_core, "postgres", True)
        adapter = "postgres"
    manifest = _manifest(
        manifest_types,
        _node(UID, "entity", "shop", [desired], "models/t.yml"), "shop", adapter)
    catalog = _manifest(
        manifest_types,
        _node("table.core.t", "table", None, [catalog_check], None), None, adapter)
    prev = previous_check if previous_check is not None else desired
    previous = _manifest(
        manifest_types,
        _node(UID, "entity", "shop", [prev], "models/t.yml"), "shop", adapter)
    modes = {UID: {"ck_t_1": "native"}}
    cs = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)
    changes = field(cs, "changes")
    return [c for c in changes if field(c, "kind") in CONSTRAINT_KINDS]


def _summary(changes):
    return [(field(c, "kind"), field(c, "constraint")) for c in changes]


NO_CHANGE = [c for c in CASES if c[0] in (1, 2, 4, 6)]
ADD_DROP = [c for c in CASES if c[0] in (3, 5)]


@pytest.mark.parametrize("case", NO_CHANGE,
                         ids=["case" + str(c[0]) for c in NO_CHANGE])
def test_no_check_changes(deps, case):
    changes = _run(deps, case)
    assert changes == [], _summary(changes)


@pytest.mark.parametrize("case", ADD_DROP,
                         ids=["case" + str(c[0]) for c in ADD_DROP])
def test_add_and_drop(deps, case):
    changes = _run(deps, case)
    summary = _summary(changes)
    assert sorted(summary) == sorted([
        ("add_constraint", "ck_t_1"),
        ("drop_constraint", "t_a_check"),
    ]), summary
    for c in changes:
        if field(c, "kind") == "drop_constraint":
            assert field(c, "detail")["name"] == "t_a_check"


def test_case7_drop_then_add(deps):
    changes = _run(deps, CASES[6])
    summary = _summary(changes)
    assert summary == [
        ("drop_constraint", "ck_t_1"),
        ("add_constraint", "ck_t_1"),
    ], summary
    assert field(changes[0], "detail")["name"] == "ck_t_1"