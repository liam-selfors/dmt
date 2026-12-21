# hotdocs-criterion: sha256:370c4ff4c462489769b3e03293b551361b805d918053007f33181f7843a14a7b
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    dirs = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in [Path.cwd()] + list(Path.cwd().resolve().parents):
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in Path(__file__).resolve().parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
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


_CACHE = {}


def _load_dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _CACHE[slug] = existing
        return existing
    path = _dep_path(slug)
    if path is None:
        pytest.fail("cannot locate dependency " + slug)
    module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


def mt():
    return _load_dep("manifest-types")


def dc():
    return _load_dep("dialect-core")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UID = "entity.shop.t"
CAT_UID = "table.core.t"


def _dialect(constraint_names):
    d = dc().BaseDialect()
    d.capabilities = dataclasses.replace(d.capabilities, constraint_names=constraint_names)
    return d


def _entity_columns():
    m = mt()
    return [
        m.Column(name="id", type="integer", nullable=False),
        m.Column(name="hours", type="integer", nullable=True),
    ]


def _catalog_columns():
    m = mt()
    return [
        m.Column(name="id", type="integer", nullable=False,
                 meta={"physical_type": "INTEGER"}),
        m.Column(name="hours", type="integer", nullable=True,
                 meta={"physical_type": "INTEGER"}),
    ]


def _manifest(checks, with_pk=True):
    m = mt()
    node = m.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=_entity_columns(),
        primary_key=(m.KeyConstraint(name="pk_t", columns=["id"], enforcement="native")
                     if with_pk else None),
        checks=[m.Check(name=n, expression=e, enforcement="native") for n, e in checks],
        original_file_path="models/t.yml",
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def _catalog(pk_name, checks):
    m = mt()
    node = m.Node(
        unique_id=CAT_UID,
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=_catalog_columns(),
        primary_key=(m.KeyConstraint(name=pk_name, columns=["id"], enforcement="native")
                     if pk_name else None),
        checks=[m.Check(name=n, expression=e, enforcement="native") for n, e in checks],
        original_file_path=None,
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={CAT_UID: node},
    )


def _modes(names):
    return {UID: {n: "native" for n in names}}


def test_check_changes_carry_expression_with_generated_names():
    manifest = _manifest([("ck_t_hours", "hours > 0 and hours <= 20")])
    previous = _manifest([("ck_t_hours", "hours > 0 and hours <= 20")])
    catalog = _catalog("t_pkey", [("t_hours_check", "((hours > 0) AND (hours <= 24))")])
    result = diff_engine.diff(manifest, catalog, _dialect(False),
                              _modes(["pk_t", "ck_t_hours"]), previous=previous)
    changes = field(result, "changes")
    check_changes = [
        c for c in changes
        if field(c, "kind") in ("add_constraint", "drop_constraint")
        and field(c, "constraint_kind") == "check"
    ]
    assert len(check_changes) == 2, check_changes

    adds = [c for c in check_changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in check_changes if field(c, "kind") == "drop_constraint"]
    assert len(adds) == 1 and len(drops) == 1

    add = adds[0]
    assert field(add, "constraint") == "ck_t_hours"
    assert field(add, "detail") == {"mode": "native", "expression": "hours > 0 and hours <= 20"}
    assert field(add, "message") == "add check ck_t_hours on core.t: hours > 0 and hours <= 20"

    drop = drops[0]
    assert field(drop, "detail") == {"name": "t_hours_check",
                                     "expression": "((hours > 0) AND (hours <= 24))"}
    assert field(drop, "message") == (
        "drop check t_hours_check on core.t: ((hours > 0) AND (hours <= 24))")


def test_changed_check_with_kept_names_drops_then_adds():
    manifest = _manifest([("ck_t_hours", "hours <= 20")])
    previous = _manifest([("ck_t_hours", "hours <= 24")])
    catalog = _catalog("pk_t", [("ck_t_hours", "(hours <= 24)")])
    result = diff_engine.diff(manifest, catalog, _dialect(True),
                              _modes(["pk_t", "ck_t_hours"]), previous=previous)
    changes = field(result, "changes")
    assert [field(c, "kind") for c in changes] == ["drop_constraint", "add_constraint"], changes
    assert field(changes[0], "message") == "drop check ck_t_hours on core.t: (hours <= 24)"
    assert field(changes[1], "message") == "add check ck_t_hours on core.t: hours <= 20"


def test_primary_key_add_message_has_no_expression():
    manifest = _manifest([])
    previous = _manifest([])
    catalog = _catalog(None, [])
    result = diff_engine.diff(manifest, catalog, _dialect(True),
                              _modes(["pk_t"]), previous=previous)
    changes = field(result, "changes")
    pk_adds = [
        c for c in changes
        if field(c, "kind") == "add_constraint" and field(c, "constraint") == "pk_t"
    ]
    assert len(pk_adds) == 1, changes
    assert field(pk_adds[0], "message") == "add primary_key pk_t on core.t"
    assert field(pk_adds[0], "detail") == {"mode": "native"}