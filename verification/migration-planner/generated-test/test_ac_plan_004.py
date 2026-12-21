# hotdocs-criterion: sha256:7a707740fe0dc15e514db56d44c85246df3e43d818373b4d87f0b35fb7ceed03
import copy
import dataclasses
import importlib
import importlib.util
import os
import sys
import types
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Optional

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


def _start_points():
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    try:
        starts.append(Path(os.getcwd()).resolve())
    except Exception:
        pass
    for entry in sys.path:
        try:
            if entry:
                starts.append(Path(entry).resolve())
        except Exception:
            pass
    return starts


def _candidate_gen_dirs():
    seen = []
    for start in _start_points():
        for p in [start] + list(start.parents):
            try:
                if p.name == "gen" and p.is_dir() and p not in seen:
                    seen.append(p)
                g = p / "gen"
                if g.is_dir() and g not in seen:
                    seen.append(g)
            except Exception:
                pass
    return seen


def _dep_path(slug):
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


def _has_attrs(mod, attrs):
    return isinstance(mod, types.ModuleType) and all(hasattr(mod, a) for a in attrs)


def _find_loaded(module_name, attrs):
    mod = sys.modules.get(module_name)
    if _has_attrs(mod, attrs):
        return mod
    for value in list(vars(migration_planner).values()):
        if _has_attrs(value, attrs):
            return value
    for key, mod in list(sys.modules.items()):
        if key.startswith("_pytest") or key == "pytest":
            continue
        if _has_attrs(mod, attrs):
            return mod
    return None


def _load_dep(slug, attrs):
    module_name = slug.replace("-", "_")
    found = _find_loaded(module_name, attrs)
    if found is not None:
        return found
    path = _dep_path(slug)
    if path is not None:
        return load_module(str(path), module_name)
    try:
        mod = importlib.import_module(module_name)
        if _has_attrs(mod, attrs):
            return mod
    except Exception:
        pass
    return None


# Local stand-ins with the documented manifest-types fields, used only when
# the manifest-types module cannot be located from this test's environment.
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
class _KeyConstraint:
    name: Optional[str] = None
    columns: list = dc_field(default_factory=list)
    enforcement: str = "auto"


@dataclass
class _ForeignKey:
    name: Optional[str] = None
    columns: list = dc_field(default_factory=list)
    ref_unique_id: Optional[str] = None
    referenced_columns: list = dc_field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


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


def _fallback_mt():
    mod = types.SimpleNamespace()
    mod.Column = _Column
    mod.KeyConstraint = _KeyConstraint
    mod.ForeignKey = _ForeignKey
    mod.Node = _Node
    mod.Manifest = _Manifest
    mod.new_metadata = lambda: {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }
    return mod


MT_ATTRS = ("Manifest", "Node", "Column", "ForeignKey", "KeyConstraint")
DC_ATTRS = ("BaseDialect", "UnsupportedOperation")


@pytest.fixture
def deps():
    dc = _load_dep("dialect-core", DC_ATTRS)
    mt = _load_dep("manifest-types", MT_ATTRS)
    if mt is None:
        mt = _fallback_mt()
    if dc is None:
        pytest.fail("cannot locate dependency dialect-core")
    return mt, dc


def _metadata(mt):
    nm = getattr(mt, "new_metadata", None)
    if nm is not None:
        return nm()
    return _fallback_mt().new_metadata()


def _entity(mt, name, other):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name=other + "_id", type="bigint", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_" + name, columns=["id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_" + name + "_" + other,
                columns=[other + "_id"],
                ref_unique_id="entity.shop." + other,
                referenced_columns=["id"],
                optional=True,
            )
        ],
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt):
    return mt.Manifest(
        metadata=_metadata(mt),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.a": _entity(mt, "a", "b"),
            "entity.shop.b": _entity(mt, "b", "a"),
        },
    )


def _catalog(mt):
    return mt.Manifest(
        metadata=_metadata(mt),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )


def _lite_dialect(dc):
    class LiteDialect(dc.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            caps = copy.deepcopy(self.capabilities)
            alter_add = dict(field(caps, "alter_add"))
            alter_add["foreign_key"] = False
            if isinstance(caps, dict):
                caps["alter_add"] = alter_add
                caps["dialect"] = "lite"
            else:
                caps.alter_add = alter_add
                caps.dialect = "lite"
            self.capabilities = caps
            self.name = "lite"

    return LiteDialect()


def test_ac_plan_004_cyclic_foreign_keys_added_after_create(deps):
    mt, dc = deps
    p = migration_planner.plan(_manifest(mt), _catalog(mt), dc.BaseDialect())
    steps = list(field(p, "steps"))

    create_positions = []
    for pos, s in enumerate(steps):
        if field(s, "kind") == "create_table":
            assert field(s, "phase") == "create_table"
            assert field(s, "unique_id") in ("entity.shop.a", "entity.shop.b")
            assert "FOREIGN KEY" not in field(s, "sql").upper(), field(s, "sql")
            create_positions.append(pos)
    created = {field(steps[i], "unique_id") for i in create_positions}
    assert created == {"entity.shop.a", "entity.shop.b"}

    for s in steps:
        if field(s, "phase") == "create_table":
            assert "FOREIGN KEY" not in field(s, "sql").upper(), field(s, "sql")

    fk_positions = {}
    for pos, s in enumerate(steps):
        sql = field(s, "sql")
        if "FOREIGN KEY" in sql.upper():
            assert field(s, "phase") == "add_constraint", s
            assert field(s, "kind") == "add_constraint", s
            for fk in ("fk_a_b", "fk_b_a"):
                if fk in sql:
                    fk_positions[fk] = (pos, s)

    assert set(fk_positions) == {"fk_a_b", "fk_b_a"}
    a_pos, a_step = fk_positions["fk_a_b"]
    b_pos, b_step = fk_positions["fk_b_a"]
    assert field(a_step, "unique_id") == "entity.shop.a"
    assert field(b_step, "unique_id") == "entity.shop.b"
    assert field(a_step, "classification") == "additive"
    assert field(b_step, "classification") == "additive"
    assert field(a_step, "description") == "add foreign_key fk_a_b on core.a"
    assert field(b_step, "description") == "add foreign_key fk_b_a on core.b"
    assert list(field(a_step, "reasons")) == []
    assert list(field(b_step, "reasons")) == []
    assert max(create_positions) < min(a_pos, b_pos)


def test_ac_plan_004_cycle_on_dialect_without_alter_add_fk_raises(deps):
    mt, dc = deps
    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(_manifest(mt), _catalog(mt), _lite_dialect(dc))
    text = str(excinfo.value)
    messages = "\n".join(getattr(excinfo.value, "messages", []) or [])
    combined = text + "\n" + messages
    assert "foreign key cycle" in combined
    assert "enforcement: test" in combined