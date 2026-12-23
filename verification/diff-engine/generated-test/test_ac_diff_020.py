# hotdocs-criterion: sha256:94b362a43d727fa4d6d16e57fbd1f0e958fbec84b3d437b9fc0158e11a3b84f0
"""AC-DIFF-020: native/informational constraints are matched before test-mode ones.

Given a dialect whose capabilities have constraint_names false and
drop_constraint false, a desired test-mode constraint declared before an
equivalent native one, and a catalog holding exactly one such constraint,
diff reports no change: the native constraint claims the catalog constraint
regardless of declared order.
"""

import dataclasses
import importlib.util
import os
import re
import sys
import types
from pathlib import Path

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


# ---------------------------------------------------------------------------
# Locating the real dependencies (as diff_engine itself shares them)
# ---------------------------------------------------------------------------


def _module_from_diff_engine(module_name):
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType) and getattr(value, "__name__", None) == module_name:
            return value
    return None


def _candidate_gen_dirs():
    seen = []

    def add(p):
        try:
            p = Path(p).resolve()
        except Exception:
            return
        if p not in seen:
            seen.append(p)

    starts = [Path(diff_engine.__file__).resolve(), Path(__file__).resolve(), Path(os.getcwd()).resolve()]
    for entry in sys.path:
        if entry:
            starts.append(Path(entry))
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if f and os.sep + "gen" + os.sep in f:
            starts.append(Path(f))
    for start in starts:
        try:
            start = start.resolve()
        except Exception:
            continue
        chain = [start] + list(start.parents)
        for p in chain:
            if p.name == "gen":
                add(p)
            add(p / "gen")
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    found = _module_from_diff_engine(module_name)
    if found is not None:
        return found
    path = _dependency_path(slug)
    if path is None:
        return None
    try:
        return load_module(str(path), module_name)
    except Exception:
        sys.modules.pop(module_name, None)
        return None


# ---------------------------------------------------------------------------
# Fallback shapes, matching the documented manifest-types / dialect-core data
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class _Check:
    name: str = None
    expression: str = None
    enforcement: str = "auto"


@dataclasses.dataclass
class _KeyConstraint:
    name: str = None
    columns: list = dataclasses.field(default_factory=list)
    enforcement: str = "auto"


@dataclasses.dataclass
class _Column:
    name: str = None
    type: str = None
    nullable: bool = True
    default: str = None
    identity: bool = False
    description: str = ""
    classification: str = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: list = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: str = None


@dataclasses.dataclass
class _Node:
    unique_id: str = None
    resource_type: str = None
    package: str = None
    name: str = None
    database: str = None
    schema: str = None
    source_name: str = None
    description: str = ""
    subject_area: str = None
    tags: list = dataclasses.field(default_factory=list)
    owner: str = None
    meta: dict = dataclasses.field(default_factory=dict)
    columns: list = dataclasses.field(default_factory=list)
    primary_key: object = None
    unique_keys: list = dataclasses.field(default_factory=list)
    foreign_keys: list = dataclasses.field(default_factory=list)
    checks: list = dataclasses.field(default_factory=list)
    indexes: list = dataclasses.field(default_factory=list)
    physical: dict = dataclasses.field(default_factory=dict)
    grants: list = dataclasses.field(default_factory=list)
    renamed_from: str = None
    original_file_path: str = None


@dataclasses.dataclass
class _Manifest:
    metadata: dict = dataclasses.field(default_factory=dict)
    project_name: str = None
    target_name: str = None
    adapter_type: str = None
    defaults: dict = dataclasses.field(default_factory=dict)
    nodes: dict = dataclasses.field(default_factory=dict)


def _fallback_metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


@dataclasses.dataclass
class _Capabilities:
    dialect: str = "ansi"
    modes: dict = dataclasses.field(default_factory=lambda: {
        "primary_key": ["native"], "unique": ["native"],
        "foreign_key": ["native"], "check": ["native"]})
    defaults: dict = dataclasses.field(default_factory=lambda: {
        "primary_key": "native", "unique": "native",
        "foreign_key": "native", "check": "native"})
    inline: dict = dataclasses.field(default_factory=lambda: {
        "primary_key": True, "unique": True, "foreign_key": True, "check": True})
    alter_add: dict = dataclasses.field(default_factory=lambda: {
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

    def __init__(self):
        self.capabilities = _Capabilities()
        self.physical_aliases = {}
        self._bound = None

    def bind(self, manifest):
        self._bound = manifest
        return self

    def normalize_physical(self, text):
        t = re.sub(r"\s+", " ", str(text).strip().upper())
        t = re.sub(r"\s*([(),])\s*", r"\1", t)
        return t

    def logical_type(self, physical):
        t = self.normalize_physical(physical)
        mapping = {"INTEGER": "integer", "INT": "integer", "BIGINT": "bigint",
                   "SMALLINT": "smallint", "VARCHAR": "string", "BOOLEAN": "boolean"}
        return mapping.get(t, t.lower())

    def normalize_default(self, raw):
        if raw is None:
            return None
        return str(raw).strip()

    def quote_identifier(self, name):
        return name

    def string_literal(self, value):
        return "'" + str(value).replace("'", "''") + "'"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def deps():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")
    return mt, dc


def _ctor(mt, name, fallback):
    if mt is not None and hasattr(mt, name):
        return getattr(mt, name)
    return fallback


def _metadata(mt):
    if mt is not None and hasattr(mt, "new_metadata"):
        try:
            return mt.new_metadata()
        except Exception:
            pass
    return _fallback_metadata()


def _make_dialect(dc):
    dialect = None
    if dc is not None and hasattr(dc, "BaseDialect"):
        try:
            dialect = dc.BaseDialect(quoting=False)
        except Exception:
            dialect = None
    if dialect is None:
        dialect = _FallbackDialect()
    caps = dialect.capabilities
    if dataclasses.is_dataclass(caps) and not isinstance(caps, type):
        new_caps = dataclasses.replace(caps, constraint_names=False, drop_constraint=False)
    else:
        new_caps = caps
        new_caps.constraint_names = False
        new_caps.drop_constraint = False
    try:
        dialect.capabilities = new_caps
    except AttributeError:
        pass
    assert dialect.capabilities.constraint_names is False
    assert dialect.capabilities.drop_constraint is False
    return dialect


UID = "entity.shop.t"
TABLE_UID = "table.core.t"


def _id_column(mt, catalog=False):
    Column = _ctor(mt, "Column", _Column)
    kwargs = dict(
        name="id",
        type="integer",
        nullable=False,
        default=None,
        identity=False,
        description="",
    )
    if catalog:
        kwargs["meta"] = {"physical_type": "INTEGER"}
    return Column(**kwargs)


def _node(mt, **kwargs):
    Node = _ctor(mt, "Node", _Node)
    return Node(**kwargs)


def _manifest(mt, **kwargs):
    Manifest = _ctor(mt, "Manifest", _Manifest)
    return Manifest(**kwargs)


def _desired_manifest(mt, checks=None, unique_keys=None):
    node = _node(
        mt,
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[_id_column(mt)],
        primary_key=None,
        unique_keys=list(unique_keys or []),
        foreign_keys=[],
        checks=list(checks or []),
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )
    return _manifest(
        mt,
        metadata=_metadata(mt),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def _catalog(mt, checks=None, unique_keys=None):
    node = _node(
        mt,
        unique_id=TABLE_UID,
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[_id_column(mt, catalog=True)],
        primary_key=None,
        unique_keys=list(unique_keys or []),
        foreign_keys=[],
        checks=list(checks or []),
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )
    return _manifest(
        mt,
        metadata=_metadata(mt),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={TABLE_UID: node},
    )


def test_check_native_matched_before_test_no_change(deps):
    mt, dc = deps
    Check = _ctor(mt, "Check", _Check)
    dialect = _make_dialect(dc)
    manifest = _desired_manifest(
        mt,
        checks=[
            Check(name="ck_t", expression="id > 0", enforcement="test"),
            Check(name="ck_n", expression="(id > 0)", enforcement="native"),
        ],
    )
    catalog = _catalog(
        mt,
        checks=[Check(name="SYS_C0001", expression="(id > 0)", enforcement="auto")],
    )
    modes = {UID: {"ck_t": "test", "ck_n": "native"}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))
    assert changes == [], "expected no change, got: " + repr(changes)


def test_unique_native_matched_before_test_no_change(deps):
    mt, dc = deps
    KeyConstraint = _ctor(mt, "KeyConstraint", _KeyConstraint)
    dialect = _make_dialect(dc)
    manifest = _desired_manifest(
        mt,
        unique_keys=[
            KeyConstraint(name="uq_t", columns=["id"], enforcement="test"),
            KeyConstraint(name="uq_n", columns=["id"], enforcement="native"),
        ],
    )
    catalog = _catalog(
        mt,
        unique_keys=[KeyConstraint(name="SYS_C0002", columns=["id"], enforcement="auto")],
    )
    modes = {UID: {"uq_t": "test", "uq_n": "native"}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))
    assert changes == [], "expected no change, got: " + repr(changes)