# hotdocs-criterion: sha256:e3bb70190f872699aa98d017fd9bb6b1da4a097a52f128ae7d3678347387de6b
import importlib.util
import os
import sys
import types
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


def _has_all(mod, attrs):
    return all(hasattr(mod, a) for a in attrs)


def _from_loaded(module_name, attrs):
    existing = sys.modules.get(module_name)
    if isinstance(existing, types.ModuleType) and _has_all(existing, attrs):
        return existing
    # migration_planner's own globals
    for value in list(vars(migration_planner).values()):
        if isinstance(value, types.ModuleType) and _has_all(value, attrs):
            return value
    # any loaded module (loaders may key modules dynamically)
    for mod in list(sys.modules.values()):
        if isinstance(mod, types.ModuleType) and _has_all(mod, attrs):
            return mod
    return None


def _gen_dirs():
    found = []
    starts = [
        Path(migration_planner.__file__).resolve(),
        Path(__file__).resolve(),
        Path(os.getcwd()).resolve() / "x",
    ]
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in found:
                found.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in found:
                found.append(cand)
    return found


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    gens = _gen_dirs()
    for gen in gens:
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    for gen in gens:
        for pattern in (
            "*/" + module_name + ".py",
            "*/*/" + module_name + ".py",
            "*/" + module_name + "/__init__.py",
            "*/*/" + module_name + "/__init__.py",
        ):
            for hit in sorted(gen.glob(pattern)):
                if hit.is_file():
                    return hit
    return None


def _warm_planner():
    # Give the planner a chance to load its dependencies lazily.
    try:
        migration_planner.plan(None, None, None)
    except BaseException:
        pass


def _dep(slug, attrs):
    module_name = slug.replace("-", "_")
    mod = _from_loaded(module_name, attrs)
    if mod is not None:
        return mod
    _warm_planner()
    mod = _from_loaded(module_name, attrs)
    if mod is not None:
        return mod
    path = _dep_path(slug)
    if path is None:
        pytest.fail("cannot locate dependency " + slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


@pytest.fixture
def mt():
    return _dep("manifest-types", ["Manifest", "Node", "Column", "Check", "new_metadata"])


@pytest.fixture
def dc(mt):
    return _dep("dialect-core", ["BaseDialect", "resolve_enforcement"])


def _manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _entity(mt, name, *, physical=None, checks=None):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[mt.Column(name="id", type="integer")],
        checks=checks or [],
        physical=physical or {},
        original_file_path="models/" + name + ".yml",
    )


def _messages(exc):
    msgs = getattr(exc, "messages", None)
    return list(msgs) if msgs is not None else str(exc).split("\n")


def test_unknown_physical_option_raises_plan_error_prefixed(mt, dc):
    dialect = dc.BaseDialect()
    assert dialect.name == "ansi"
    u = _entity(mt, "u", physical={"ansi": {"x": 1}})
    manifest = _manifest(mt, {"entity.shop.u": u})
    catalog = _manifest(mt, {}, project_name=None)

    with pytest.raises(migration_planner.PlanError) as info:
        migration_planner.plan(manifest, catalog, dialect)

    exc = info.value
    text = str(exc)
    assert text.startswith("entity.shop.u"), text
    msgs = _messages(exc)
    assert any(
        m.startswith("entity.shop.u") and "unknown physical option x" in m
        for m in msgs
    ), msgs


def test_strict_with_test_enforced_check_raises_plan_error(mt, dc):
    dialect = dc.BaseDialect()
    v = _entity(
        mt,
        "v",
        checks=[mt.Check(name="ck_v_1", expression="id >= 0", enforcement="test")],
    )
    manifest = _manifest(mt, {"entity.shop.v": v})
    catalog = _manifest(mt, {}, project_name=None)

    with pytest.raises(migration_planner.PlanError) as info:
        migration_planner.plan(manifest, catalog, dialect, strict=True)

    exc = info.value
    assert "strict_constraints" in str(exc), str(exc)
    msgs = _messages(exc)
    assert any("strict_constraints" in m for m in msgs), msgs
    assert all(m.startswith("entity.shop.v") for m in msgs), msgs