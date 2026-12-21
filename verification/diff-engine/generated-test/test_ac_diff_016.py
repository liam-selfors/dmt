# hotdocs-criterion: sha256:672702d86a4f7bbb5cb1b9525250d0699a3a3016cec6c2ed9c9d5b5287f6ceed
"""AC-DIFF-016: checks are matched by name or by equivalent expression (R-DIFF-007)."""

import copy
import dataclasses
import importlib.util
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


MT_ATTRS = ("Manifest", "Node", "Check", "Column")
DC_ATTRS = ("BaseDialect", "Capabilities")


def _has_attrs(mod, attrs):
    if mod is None:
        return False
    try:
        return all(hasattr(mod, a) for a in attrs)
    except Exception:
        return False


def _gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path.cwd().resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in seen:
                seen.append(p)
            g = p / "gen"
            try:
                if g.is_dir() and g not in seen:
                    seen.append(g)
            except OSError:
                pass
    return seen


def _file_candidates(slug):
    module_name = slug.replace("-", "_")
    found = []
    for gen in _gen_dirs():
        for s in (slug, "comp-" + slug):
            base = gen / s
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            if flat.is_file():
                found.append(flat)
            elif pkg.is_file():
                found.append(pkg)
        try:
            for p in gen.glob("*/" + module_name + ".py"):
                if p not in found:
                    found.append(p)
            for p in gen.glob("*/" + module_name + "/__init__.py"):
                if p not in found:
                    found.append(p)
        except OSError:
            pass
    return found


def _scan_loaded(attrs, module_name):
    m = sys.modules.get(module_name)
    if _has_attrs(m, attrs):
        return m
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType) and _has_attrs(value, attrs):
            return value
    for name, value in list(sys.modules.items()):
        if isinstance(value, types.ModuleType) and module_name in name and _has_attrs(value, attrs):
            return value
    return None


def _warm_up():
    empty = types.SimpleNamespace(
        metadata={}, project_name="shop", target_name="dev", adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False}, nodes={},
    )
    try:
        diff_engine.diff(empty, empty, types.SimpleNamespace(name="duckdb"), {})
    except Exception:
        pass


def _find_dependency(slug, attrs):
    module_name = slug.replace("-", "_")
    mod = _scan_loaded(attrs, module_name)
    if mod is not None:
        return mod
    for path in _file_candidates(slug):
        try:
            mod = load_module(path, module_name)
        except Exception:
            sys.modules.pop(module_name, None)
            continue
        if _has_attrs(mod, attrs):
            return mod
    return None


# ---------- fallbacks, used only when the real dependency cannot be located ----------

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
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Any = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Any = None


@dataclass
class _Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Any = None
    schema: Optional[str] = None
    source_name: Any = None
    description: str = ""
    subject_area: Any = None
    tags: list = dc_field(default_factory=list)
    owner: Any = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Any = None
    original_file_path: Any = None


@dataclass
class _Manifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: Any = None
    target_name: Any = None
    adapter_type: Any = None
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)


def _new_metadata():
    return {"dmt_schema_version": 1, "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"}


_FALLBACK_MT = types.SimpleNamespace(
    Check=_Check, Column=_Column, Node=_Node, Manifest=_Manifest, new_metadata=_new_metadata,
)


@dataclass
class _Capabilities:
    dialect: str = "ansi"
    modes: dict = dc_field(default_factory=lambda: {
        "primary_key": ["native"], "unique": ["native"], "foreign_key": ["native"], "check": ["native"]})
    defaults: dict = dc_field(default_factory=lambda: {
        "primary_key": "native", "unique": "native", "foreign_key": "native", "check": "native"})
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
    variant = None
    quote_open = '"'
    quote_close = '"'
    physical_aliases = {}

    def __init__(self, name, caps):
        self.name = name
        self.capabilities = caps

    def bind(self, manifest):
        return self

    def accepted_value_checks(self, n):
        return []

    def quote_identifier(self, name):
        return name

    def normalize_physical(self, text):
        return " ".join(str(text).upper().split())

    def logical_type(self, physical):
        p = self.normalize_physical(physical)
        if p.startswith("DECIMAL"):
            return p.lower()
        return {"INTEGER": "integer"}.get(p, p.lower())

    def render_type(self, type_text):
        return str(type_text).upper()

    def normalize_default(self, raw):
        return raw

    def string_literal(self, value):
        return "'" + str(value).replace("'", "''") + "'"


@pytest.fixture(scope="module")
def deps():
    mt = _find_dependency("manifest-types", MT_ATTRS)
    dc = _find_dependency("dialect-core", DC_ATTRS)
    if mt is None or dc is None:
        _warm_up()
        if mt is None:
            mt = _scan_loaded(MT_ATTRS, "manifest_types")
        if dc is None:
            dc = _scan_loaded(DC_ATTRS, "dialect_core")
    if mt is None:
        mt = _FALLBACK_MT
    return mt, dc


ENTITY_ID = "entity.shop.t"
TABLE_ID = "table.core.t"


def make_dialect(dialect_core, name, constraint_names):
    if dialect_core is None:
        caps = _Capabilities(dialect=name, constraint_names=constraint_names)
        return _FallbackDialect(name, caps)
    base_caps = dialect_core.BaseDialect().capabilities
    try:
        caps = dataclasses.replace(base_caps, dialect=name, constraint_names=constraint_names)
    except TypeError:
        caps = copy.deepcopy(base_caps)
        caps.dialect = name
        caps.constraint_names = constraint_names

    class FakeDialect(dialect_core.BaseDialect):
        pass

    FakeDialect.name = name
    dialect = FakeDialect()
    try:
        dialect.capabilities = caps
    except AttributeError:
        FakeDialect.capabilities = caps
    return dialect


def _metadata(mt):
    fn = getattr(mt, "new_metadata", None)
    return fn() if fn is not None else _new_metadata()


def make_columns(mt, catalog):
    specs = [
        ("a", "integer", "INTEGER"),
        ("b", "integer", "INTEGER"),
        ("x", "integer", "INTEGER"),
        ("amount", "decimal(12,2)", "DECIMAL(12,2)"),
    ]
    cols = []
    for name, logical, physical in specs:
        if catalog:
            cols.append(mt.Column(name=name, type=logical, meta={"physical_type": physical}))
        else:
            cols.append(mt.Column(name=name, type=logical))
    return cols


def make_manifest(mt, adapter_type, check_name, check_expr):
    node = mt.Node(
        unique_id=ENTITY_ID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=make_columns(mt, False),
        checks=[mt.Check(name=check_name, expression=check_expr, enforcement="native")],
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=_metadata(mt),
        project_name="shop",
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={ENTITY_ID: node},
    )


def make_catalog(mt, adapter_type, check_name, check_expr):
    node = mt.Node(
        unique_id=TABLE_ID,
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=make_columns(mt, True),
        checks=[mt.Check(name=check_name, expression=check_expr, enforcement="native")],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=_metadata(mt),
        project_name=None,
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={TABLE_ID: node},
    )


SAME = "<same as desired>"

CASES = [
    ("D", "a is null or a >= b", "t_a_check", "((a IS NULL) OR (a >= b))", SAME),
    ("D", "a <> 0 and b <= 24", "t_a_check", '(("A" != 0) AND (b <= 24))', SAME),
    ("D", "(a + b) * x > 0", "t_a_check", "((a + (b * x)) > 0)", SAME),
    ("D", "amount >=> 0", "t_a_check", "(AMOUNT >=> 0)", SAME),
    ("D", "amount >=> 0", "t_a_check", "(amount >=> 1)", SAME),
    ("P", "(a >= 0) AND (a <= 10)", "ck_t_1", "((a >= 0) AND (a <= 10))", "a >= 0 and a <= 10"),
    ("P", "a >= 0 and a <= 10", "ck_t_1", "((a >= 0) AND (a < 10))", "a >= 0 and a < 10"),
]

CHECK_NAMES = {"ck_t_1", "t_a_check"}


def constraint_name_of(change):
    detail = field(change, "detail") or {}
    if field(change, "kind") == "drop_constraint" and "name" in detail:
        return detail["name"]
    return field(change, "constraint")


def check_changes(change_set):
    result = []
    for change in field(change_set, "changes"):
        kind = field(change, "kind")
        if kind not in ("add_constraint", "drop_constraint"):
            continue
        name = constraint_name_of(change)
        if field(change, "constraint_kind") == "check" or name in CHECK_NAMES:
            result.append((kind, name))
    return result


def run_case(deps, index):
    mt, dc = deps
    dialect_key, desired, cat_name, cat_expr, prev = CASES[index - 1]
    if dialect_key == "D":
        dialect = make_dialect(dc, "duckdb", False)
        adapter = "duckdb"
    else:
        dialect = make_dialect(dc, "postgres", True)
        adapter = "postgres"
    manifest = make_manifest(mt, adapter, "ck_t_1", desired)
    catalog = make_catalog(mt, adapter, cat_name, cat_expr)
    if prev == SAME:
        previous = make_manifest(mt, adapter, "ck_t_1", desired)
    else:
        previous = make_manifest(mt, adapter, "ck_t_1", prev)
    modes = {ENTITY_ID: {"ck_t_1": "native"}}
    change_set = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)
    return check_changes(change_set)


@pytest.mark.parametrize("index", [1, 2, 4, 6])
def test_equivalent_checks_give_no_check_changes(deps, index):
    assert run_case(deps, index) == []


@pytest.mark.parametrize("index", [3, 5])
def test_non_equivalent_unnamed_check_is_replaced(deps, index):
    changes = run_case(deps, index)
    assert len(changes) == 2
    assert sorted(changes) == sorted(
        [("add_constraint", "ck_t_1"), ("drop_constraint", "t_a_check")]
    )


def test_named_check_with_changed_expression_drops_then_adds(deps):
    changes = run_case(deps, 7)
    assert changes == [("drop_constraint", "ck_t_1"), ("add_constraint", "ck_t_1")]