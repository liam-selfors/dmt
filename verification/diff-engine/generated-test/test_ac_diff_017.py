# hotdocs-criterion: sha256:6d0c54804d811eec4b0af4b669154d81f6168e5c3986bcfb847b71eae32d0a6a
"""AC-DIFF-017 (covers R-DIFF-013): check add/drop changes carry the check's
expression in detail and message; other constraint kinds keep plain messages."""

import copy
import importlib.util
import os
import sys
import types
from pathlib import Path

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


MT_ATTRS = ("Manifest", "Node", "Check", "KeyConstraint", "Column", "new_metadata")
DC_ATTRS = ("BaseDialect", "Capabilities", "resolve_enforcement")


def _has_attrs(mod, attrs):
    return isinstance(mod, types.ModuleType) and all(hasattr(mod, a) for a in attrs)


def _scan_loaded(module_name, attrs):
    mod = sys.modules.get(module_name)
    if _has_attrs(mod, attrs):
        return mod
    # Modules diff_engine itself holds as globals (its loaded dependencies).
    for value in list(vars(diff_engine).values()):
        if _has_attrs(value, attrs):
            return value
    # Any already-loaded module exposing the documented interface.
    for mod in list(sys.modules.values()):
        if _has_attrs(mod, attrs):
            return mod
    return None


def _candidate_gen_dirs():
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    for entry in sys.path:
        try:
            if entry:
                starts.append(Path(entry).resolve())
        except Exception:
            pass
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _trigger_dependency_loading():
    """Let diff_engine load its own dependencies through its own loader."""
    stub_manifest = types.SimpleNamespace(
        metadata={}, project_name="shop", target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )
    stub_catalog = types.SimpleNamespace(
        metadata={}, project_name=None, target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )
    try:
        diff_engine.diff(stub_manifest, stub_catalog, object(), {})
    except Exception:
        pass


def _load_dep(slug, attrs):
    module_name = slug.replace("-", "_")
    mod = _scan_loaded(module_name, attrs)
    if mod is not None:
        return mod
    for gen in _candidate_gen_dirs():
        path = _dep_path(gen, slug)
        if path is not None:
            return load_module(str(path), module_name)
    _trigger_dependency_loading()
    mod = _scan_loaded(module_name, attrs)
    if mod is not None:
        return mod
    raise RuntimeError("cannot locate dependency " + slug)


UID = "entity.shop.t"
CAT_UID = "table.core.t"


@pytest.fixture(scope="module")
def mt():
    return _load_dep("manifest-types", MT_ATTRS)


@pytest.fixture(scope="module")
def dc(mt):
    return _load_dep("dialect-core", DC_ATTRS)


def make_dialect(dc, constraint_names):
    probe = dc.BaseDialect(quoting=False)
    caps = copy.deepcopy(probe.capabilities)
    caps.constraint_names = constraint_names

    class FakeDialect(dc.BaseDialect):
        pass

    d = FakeDialect(quoting=False)
    try:
        d.capabilities = caps
    except Exception:
        pass
    if getattr(d.capabilities, "constraint_names", None) != constraint_names:
        FakeDialect.capabilities = caps
        try:
            d.capabilities = caps
        except Exception:
            pass
    return d


def make_manifest(mt, checks, with_pk=True):
    node = mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="hours", type="integer", nullable=True),
        ],
        primary_key=(
            mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="native")
            if with_pk else None
        ),
        checks=[
            mt.Check(name=n, expression=e, enforcement="native") for n, e in checks
        ],
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def make_catalog(mt, pk_name, checks):
    node = mt.Node(
        unique_id=CAT_UID,
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False,
                      meta={"physical_type": "INTEGER"}),
            mt.Column(name="hours", type="integer", nullable=True,
                      meta={"physical_type": "INTEGER"}),
        ],
        primary_key=(
            mt.KeyConstraint(name=pk_name, columns=["id"]) if pk_name else None
        ),
        checks=[mt.Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={CAT_UID: node},
    )


def changes_of(cs):
    return list(field(cs, "changes"))


def test_check_changes_carry_expression_with_platform_names(mt, dc):
    manifest = make_manifest(mt, [("ck_t_hours", "hours > 0 and hours <= 20")])
    previous = make_manifest(mt, [("ck_t_hours", "hours > 0 and hours <= 20")])
    catalog = make_catalog(
        mt, "t_pkey", [("t_hours_check", "((hours > 0) AND (hours <= 24))")]
    )
    modes = {UID: {"pk_t": "native", "ck_t_hours": "native"}}

    cs = diff_engine.diff(manifest, catalog, make_dialect(dc, False), modes,
                          previous=previous)
    check_changes = [
        c for c in changes_of(cs)
        if field(c, "constraint_kind") == "check"
        and field(c, "kind") in ("add_constraint", "drop_constraint")
    ]
    adds = [c for c in check_changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in check_changes if field(c, "kind") == "drop_constraint"]
    assert len(adds) == 1, [field(c, "message") for c in changes_of(cs)]
    assert len(drops) == 1, [field(c, "message") for c in changes_of(cs)]

    add = adds[0]
    assert field(add, "constraint") == "ck_t_hours"
    assert field(add, "detail") == {
        "mode": "native", "expression": "hours > 0 and hours <= 20"
    }
    assert field(add, "message") == (
        "add check ck_t_hours on core.t: hours > 0 and hours <= 20"
    )

    drop = drops[0]
    assert field(drop, "detail") == {
        "name": "t_hours_check",
        "expression": "((hours > 0) AND (hours <= 24))",
    }
    assert field(drop, "message") == (
        "drop check t_hours_check on core.t: ((hours > 0) AND (hours <= 24))"
    )


def test_changed_check_with_kept_names_is_dropped_then_added(mt, dc):
    manifest = make_manifest(mt, [("ck_t_hours", "hours <= 20")])
    previous = make_manifest(mt, [("ck_t_hours", "hours <= 24")])
    catalog = make_catalog(mt, "pk_t", [("ck_t_hours", "(hours <= 24)")])
    modes = {UID: {"pk_t": "native", "ck_t_hours": "native"}}

    cs = diff_engine.diff(manifest, catalog, make_dialect(dc, True), modes,
                          previous=previous)
    changes = changes_of(cs)
    assert [field(c, "kind") for c in changes] == [
        "drop_constraint", "add_constraint"
    ], [field(c, "message") for c in changes]
    assert field(changes[0], "message") == (
        "drop check ck_t_hours on core.t: (hours <= 24)"
    )
    assert field(changes[1], "message") == (
        "add check ck_t_hours on core.t: hours <= 20"
    )


def test_primary_key_add_keeps_plain_message(mt, dc):
    manifest = make_manifest(mt, [])
    previous = make_manifest(mt, [])
    catalog = make_catalog(mt, None, [])
    modes = {UID: {"pk_t": "native"}}

    cs = diff_engine.diff(manifest, catalog, make_dialect(dc, True), modes,
                          previous=previous)
    pk_adds = [
        c for c in changes_of(cs)
        if field(c, "kind") == "add_constraint" and field(c, "constraint") == "pk_t"
    ]
    assert len(pk_adds) == 1, [field(c, "message") for c in changes_of(cs)]
    assert field(pk_adds[0], "message") == "add primary_key pk_t on core.t"
    assert field(pk_adds[0], "detail") == {"mode": "native"}