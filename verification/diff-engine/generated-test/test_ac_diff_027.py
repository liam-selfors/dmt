# hotdocs-criterion: sha256:88a7d5a258ce3ff5794cc16ca77d511c07577fdbf72bfd4f950c5f98ea7665dc
import dataclasses
import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

import pytest

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dep_path(gen_dir, slug):
    module_name = slug.replace("-", "_")
    base = Path(gen_dir) / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _find_gen_dir():
    candidates = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path(os.getcwd()).resolve() / "x")
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    for entry in sys.path:
        if entry:
            try:
                starts.append(Path(entry).resolve() / "x")
            except Exception:
                pass
    for s in starts:
        for p in s.parents:
            if p.name == "gen":
                candidates.append(p)
            candidates.append(p / "gen")
    seen = set()
    for c in candidates:
        key = str(c)
        if key in seen:
            continue
        seen.add(key)
        try:
            if c.is_dir() and _dep_path(c, "manifest-types") is not None \
                    and _dep_path(c, "dialect-core") is not None:
                return c
        except Exception:
            continue
    return None


def load_dep(gen_dir, slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(gen_dir, slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# Stand-ins with the documented shapes, used only when the real dependency
# modules cannot be located on disk.
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Optional[str] = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: Optional[list] = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclasses.dataclass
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
    tags: list = dataclasses.field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = dataclasses.field(default_factory=dict)
    columns: list = dataclasses.field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dataclasses.field(default_factory=list)
    foreign_keys: list = dataclasses.field(default_factory=list)
    checks: list = dataclasses.field(default_factory=list)
    indexes: list = dataclasses.field(default_factory=list)
    physical: dict = dataclasses.field(default_factory=dict)
    grants: list = dataclasses.field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclasses.dataclass
class _Manifest:
    metadata: dict = dataclasses.field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = dataclasses.field(default_factory=dict)
    nodes: dict = dataclasses.field(default_factory=dict)


class _StandInMT:
    Column = _Column
    Node = _Node
    Manifest = _Manifest

    @staticmethod
    def new_metadata():
        return {"dmt_schema_version": 1, "dmt_version": "0.0.0",
                "generated_at": "2026-01-01T00:00:00Z", "invocation_id": "x"}


_KINDS = ["primary_key", "unique", "foreign_key", "check"]


@dataclasses.dataclass
class _Capabilities:
    dialect: str = "ansi"
    modes: dict = dataclasses.field(default_factory=lambda: {k: ["native"] for k in _KINDS})
    defaults: dict = dataclasses.field(default_factory=lambda: {k: "native" for k in _KINDS})
    inline: dict = dataclasses.field(default_factory=lambda: {k: True for k in _KINDS})
    alter_add: dict = dataclasses.field(default_factory=lambda: {k: True for k in _KINDS})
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


class _StandInDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}
    RESERVED = set()

    def __init__(self, *, quoting=False):
        self.capabilities = _Capabilities()
        self.quoting = quoting

    def bind(self, manifest):
        self._bound = manifest
        return self

    def quote_identifier(self, name):
        return name

    def relation(self, node):
        parts = [p for p in (node.database, node.schema, node.name) if p]
        return ".".join(parts)

    def normalize_physical(self, text):
        t = re.sub(r"\s+", " ", str(text).strip().upper())
        return re.sub(r"\s*([(),])\s*", r"\1", t)

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        mapping = {"BIGINT": "bigint", "INTEGER": "integer", "VARCHAR": "string",
                   "SMALLINT": "smallint", "BOOLEAN": "boolean", "DATE": "date"}
        if p in mapping:
            return mapping[p]
        return p.lower()

    def render_type(self, type_text):
        mapping = {"bigint": "BIGINT", "integer": "INTEGER", "string": "VARCHAR"}
        return mapping.get(type_text, str(type_text).upper())

    def string_literal(self, value):
        return "'" + str(value).replace("'", "''") + "'"

    def render_default(self, text):
        return text

    def normalize_default(self, raw):
        return None if raw is None else str(raw).strip()

    def accepted_value_checks(self, n):
        return []


@pytest.fixture(scope="module")
def deps():
    gen_dir = _find_gen_dir()
    if gen_dir is not None:
        mt = load_dep(gen_dir, "manifest-types")
        dc = load_dep(gen_dir, "dialect-core")
        return {"mt": mt, "dialect_factory": lambda: dc.BaseDialect(),
                "repo_root": str(gen_dir.parent)}
    return {"mt": _StandInMT, "dialect_factory": lambda: _StandInDialect(),
            "repo_root": None}


def make_manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def build_inputs(mt):
    catalog_node = mt.Node(
        unique_id="table.core.a",
        resource_type="table",
        package=None,
        name="a",
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False, default=None,
                      description="", meta={"physical_type": "BIGINT"}),
        ],
        original_file_path=None,
    )
    catalog = make_manifest(mt, None, [catalog_node])

    entity = mt.Node(
        unique_id="entity.shop.a",
        resource_type="entity",
        package="shop",
        name="a",
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False, default=None,
                      description=""),
            mt.Column(name="note", type="string", nullable=True, default=None,
                      description="A note"),
            mt.Column(name="plain", type="string", nullable=True, default=None,
                      description=""),
        ],
        original_file_path="models/a.yml",
    )
    manifest = make_manifest(mt, "shop", [entity])
    return manifest, catalog


def make_dialect(deps, comments):
    d = deps["dialect_factory"]()
    d.capabilities = dataclasses.replace(d.capabilities, comments=comments)
    return d


def run_diff(deps, comments):
    manifest, catalog = build_inputs(deps["mt"])
    dialect = make_dialect(deps, comments)
    modes = {"entity.shop.a": {}}
    if deps["repo_root"] is not None:
        result = diff_engine.diff(manifest, catalog, dialect, modes,
                                  repo_root=deps["repo_root"])
    else:
        result = diff_engine.diff(manifest, catalog, dialect, modes)
    return list(field(result, "changes"))


def summary(changes):
    return sorted((field(c, "kind"), field(c, "column")) for c in changes)


def test_comments_true_adds_comment_change_for_described_column(deps):
    changes = run_diff(deps, True)
    assert summary(changes) == sorted([
        ("add_column", "note"),
        ("add_column", "plain"),
        ("alter_column_comment", "note"),
    ])
    comment_changes = [c for c in changes if field(c, "kind") == "alter_column_comment"]
    assert len(comment_changes) == 1
    cc = comment_changes[0]
    assert field(cc, "column") == "note"
    assert field(cc, "classification") == "safe"
    assert field(cc, "detail") == {"from": "", "to": "A note"}


def test_comments_false_only_add_columns(deps):
    changes = run_diff(deps, False)
    assert summary(changes) == sorted([
        ("add_column", "note"),
        ("add_column", "plain"),
    ])