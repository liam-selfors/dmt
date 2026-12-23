# hotdocs-criterion: sha256:38d9cb1b48b3c2a48800caf31c042c39758c77032c66dde21a556ca5c58a1454
"""AC-DIFF-026 (R-DIFF-016): checks and indexes are matched by name the way
the platform stores them: case-insensitively, cut to the dialect's
max_identifier_length."""

import copy
import dataclasses
import importlib.util
import os
import sys
from collections import Counter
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


def _module_file(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _ancestor_roots():
    roots = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path.cwd().resolve())
    for entry in sys.path:
        try:
            if entry:
                starts.append(Path(entry).resolve())
        except Exception:
            pass
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if f and "site-packages" not in f:
            try:
                starts.append(Path(f).resolve())
            except Exception:
                pass
    for s in starts:
        for p in [s] + list(s.parents):
            if p not in roots:
                roots.append(p)
    return roots


def _candidate_bases(slug):
    bases = []
    for p in _ancestor_roots():
        if p.name == "gen":
            bases.append(p / slug)
            bases.append(p / ("comp-" + slug))
        bases.append(p / "gen" / slug)
        bases.append(p / "gen" / ("comp-" + slug))
    return bases


def _module_with(attrs):
    for mod in list(sys.modules.values()):
        try:
            if all(hasattr(mod, a) for a in attrs):
                return mod
        except Exception:
            continue
    return None


def _load_dependency(slug, attrs):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and all(hasattr(existing, a) for a in attrs):
        return existing
    found_mod = _module_with(attrs)
    if found_mod is not None:
        return found_mod
    for base in _candidate_bases(slug):
        try:
            found = _module_file(base, module_name)
        except OSError:
            found = None
        if found is not None:
            return load_module(str(found), module_name)
    return None


# ---------------------------------------------------------------------------
# Fallback stand-ins, shaped exactly as the documented data types, used only
# when the real dependency modules cannot be located from this test.
# ---------------------------------------------------------------------------

@dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Any = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Any = None


@dataclass
class _Check:
    name: Optional[str] = None
    expression: Optional[str] = None
    enforcement: str = "auto"


@dataclass
class _Index:
    name: Optional[str] = None
    columns: list = dc_field(default_factory=list)
    unique: bool = False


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


class _FallbackMT:
    Column = _Column
    Check = _Check
    Index = _Index
    Node = _Node
    Manifest = _Manifest

    @staticmethod
    def new_metadata():
        return {"dmt_schema_version": 1, "dmt_version": "0.0.0",
                "generated_at": "2026-01-01T00:00:00Z", "invocation_id": "x"}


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


class _FallbackDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'

    def __init__(self, *, quoting=False):
        self.capabilities = _Capabilities()
        self.physical_aliases = {}

    def bind(self, manifest):
        return self

    def quote_identifier(self, name):
        return name

    def normalize_physical(self, text):
        import re
        t = re.sub(r"\s+", " ", str(text).upper()).strip()
        return re.sub(r"\s*([(),])\s*", r"\1", t)

    def logical_type(self, physical):
        return self.normalize_physical(physical).lower()

    def normalize_default(self, raw):
        return None if raw is None else str(raw).strip()

    def accepted_value_checks(self, n):
        return []


class _FallbackDC:
    BaseDialect = _FallbackDialect
    Capabilities = _Capabilities


@pytest.fixture(scope="module")
def deps():
    mt = _load_dependency("manifest-types",
                          ["Manifest", "Node", "Check", "Index", "Column"])
    dc = _load_dependency("dialect-core", ["BaseDialect", "Capabilities"])
    return (mt or _FallbackMT), (dc or _FallbackDC)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UID = "entity.shop.t"
CK_FULL = "ck_t_amount_positive"
IX_FULL = "ix_t_amount_first"
CK_CAT = "CK_T_AMOUN"
IX_CAT = "ix_t_amoun"


def make_dialect(dc, max_len):
    base = dc.BaseDialect

    class FakeDialect(base):
        def __init__(self):
            super().__init__(quoting=False)
            caps = copy.deepcopy(self.capabilities)
            if dataclasses.is_dataclass(caps):
                caps = dataclasses.replace(caps, constraint_names=True,
                                           indexes=True,
                                           max_identifier_length=max_len)
            else:
                caps.constraint_names = True
                caps.indexes = True
                caps.max_identifier_length = max_len
            self.capabilities = caps

    return FakeDialect()


def _new_metadata(mt):
    fn = getattr(mt, "new_metadata", None)
    if fn is not None:
        return fn()
    return _FallbackMT.new_metadata()


def entity_column(mt, name):
    return mt.Column(name=name, type="integer", nullable=True)


def catalog_column(mt, name):
    return mt.Column(name=name, type="integer", nullable=True,
                     meta={"physical_type": "INTEGER"})


def make_manifest(mt, check_expr, index_columns, with_other):
    columns = [entity_column(mt, "amount")]
    if with_other:
        columns.append(entity_column(mt, "other"))
    node = mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=columns,
        checks=[mt.Check(name=CK_FULL, expression=check_expr)],
        indexes=[mt.Index(name=IX_FULL, columns=list(index_columns))],
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=_new_metadata(mt),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def make_catalog(mt, with_other):
    columns = [catalog_column(mt, "amount")]
    if with_other:
        columns.append(catalog_column(mt, "other"))
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=columns,
        checks=[mt.Check(name=CK_CAT, expression="(amount > 0)")],
        indexes=[mt.Index(name=IX_CAT, columns=["amount"])],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=_new_metadata(mt),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


MODES = {UID: {CK_FULL: "native"}}


def changes_of(change_set):
    return list(field(change_set, "changes"))


def change_name(change):
    kind = field(change, "kind")
    detail = field(change, "detail") or {}
    if kind in ("drop_constraint", "drop_index"):
        if isinstance(detail, dict) and detail.get("name"):
            return detail["name"]
        if not isinstance(detail, dict) and getattr(detail, "name", None):
            return getattr(detail, "name")
    if kind == "add_index":
        if isinstance(detail, dict) and detail.get("name"):
            return detail["name"]
    return field(change, "constraint")


def summarize(changes):
    return Counter((field(c, "kind"), change_name(c)) for c in changes)


EXPECTED_FOUR = Counter([
    ("drop_constraint", CK_CAT),
    ("add_constraint", CK_FULL),
    ("drop_index", IX_CAT),
    ("add_index", IX_FULL),
])


def _describe(changes):
    return [(field(c, "kind"), field(c, "constraint"), field(c, "detail"))
            for c in changes]


def test_cut_names_match_and_give_no_changes(deps):
    mt, dc = deps
    manifest = make_manifest(mt, "amount > 0", ["amount"], with_other=False)
    previous = copy.deepcopy(manifest)
    catalog = make_catalog(mt, with_other=False)
    result = diff_engine.diff(manifest, catalog, make_dialect(dc, 10), MODES,
                              previous=previous)
    changes = changes_of(result)
    assert changes == [], _describe(changes)


def test_changed_objects_report_catalog_name_on_drop_and_full_name_on_add(deps):
    mt, dc = deps
    manifest = make_manifest(mt, "amount >= 0", ["amount", "other"], with_other=True)
    previous = copy.deepcopy(manifest)
    previous.nodes[UID].checks[0].expression = "amount > 0"
    catalog = make_catalog(mt, with_other=True)
    result = diff_engine.diff(manifest, catalog, make_dialect(dc, 10), MODES,
                              previous=previous)
    changes = changes_of(result)
    assert summarize(changes) == EXPECTED_FOUR, _describe(changes)
    assert len(changes) == 4


def test_full_names_differ_within_63_characters(deps):
    mt, dc = deps
    manifest = make_manifest(mt, "amount > 0", ["amount"], with_other=False)
    previous = copy.deepcopy(manifest)
    catalog = make_catalog(mt, with_other=False)
    result = diff_engine.diff(manifest, catalog, make_dialect(dc, 63), MODES,
                              previous=previous)
    changes = changes_of(result)
    assert summarize(changes) == EXPECTED_FOUR, _describe(changes)
    assert len(changes) == 4