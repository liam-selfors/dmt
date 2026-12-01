# hotdocs-criterion: sha256:d40995663ab72d8ea3640e8fbd8a860f2ea5c6aba8b12ad1dca9daebe017edf4
"""AC-DIFF-013: checks from accepted_values are matched by name or by
equivalent expression, and a changed expression under the same name gives
drop_constraint then add_constraint (R-DIFF-007)."""

import copy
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
        dirs.append(Path.cwd() / "gen")
    except Exception:
        pass
    try:
        here_test = Path(__file__).resolve()
        for p in here_test.parents:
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
    tried = []
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        tried.append(str(flat))
        if flat.is_file():
            return flat
        if pkg.is_file():
            return pkg
    raise AssertionError("cannot locate dependency " + repr(slug) + "; tried " + repr(tried))


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            _CACHE[slug] = existing
            return existing
    module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


def _mt():
    return _dep("manifest-types")


def _dc():
    _mt()
    return _dep("dialect-core")


UID = "entity.p.t"
CK = "ck_t_status_values"


def _entity(accepted):
    mt = _mt()
    return mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="s",
        columns=[mt.Column(name="status", type="string", nullable=True,
                           accepted_values=list(accepted))],
        checks=[],
        original_file_path="models/t.yml",
    )


def _manifest(node):
    mt = _mt()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def _catalog(checks):
    mt = _mt()
    node = mt.Node(
        unique_id="table.s.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="s",
        columns=[mt.Column(name="status", type="string", nullable=True,
                           meta={"physical_type": "VARCHAR"})],
        checks=[mt.Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def _dialect(constraint_names):
    dc = _dc()
    d = dc.BaseDialect()
    d.capabilities = dataclasses.replace(
        copy.deepcopy(d.capabilities), constraint_names=constraint_names
    )
    return d


MODES = {UID: {CK: "native"}}


def _constraint_changes(cs):
    out = []
    for ch in field(cs, "changes"):
        kind = field(ch, "kind")
        if kind not in ("add_constraint", "drop_constraint"):
            continue
        name = field(ch, "constraint")
        if name is None:
            detail = field(ch, "detail") or {}
            name = detail.get("name") if isinstance(detail, dict) else None
        out.append((kind, name))
    return out


def test_accepted_value_check_rendering_precondition():
    dc = _dc()
    checks = dc.accepted_value_checks(_entity(["a", "b"]))
    assert len(checks) == 1
    assert field(checks[0], "name") == CK
    assert field(checks[0], "expression") == "status IN ('a', 'b')"


def test_matched_by_name_equivalent_gives_no_change():
    manifest = _manifest(_entity(["a", "b"]))
    previous = _manifest(_entity(["a", "b"]))
    catalog = _catalog([(CK, "(status IN ('a', 'b'))")])
    cs = diff_engine.diff(manifest, catalog, _dialect(True), MODES, previous=previous)
    assert _constraint_changes(cs) == []


def test_matched_by_expression_gives_no_change():
    manifest = _manifest(_entity(["a", "b"]))
    previous = _manifest(_entity(["a", "b"]))
    catalog = _catalog([("t_status_check", "(status IN ('a', 'b'))")])
    cs = diff_engine.diff(manifest, catalog, _dialect(False), MODES, previous=previous)
    assert _constraint_changes(cs) == []


def test_changed_expression_same_name_drops_then_adds():
    manifest = _manifest(_entity(["a", "b"]))
    previous = _manifest(_entity(["a"]))
    catalog = _catalog([(CK, "(status IN ('a'))")])
    cs = diff_engine.diff(manifest, catalog, _dialect(True), MODES, previous=previous)
    assert _constraint_changes(cs) == [
        ("drop_constraint", CK),
        ("add_constraint", CK),
    ]


def test_empty_catalog_checks_gives_one_add():
    manifest = _manifest(_entity(["a", "b"]))
    previous = _manifest(_entity(["a", "b"]))
    catalog = _catalog([])
    cs = diff_engine.diff(manifest, catalog, _dialect(True), MODES, previous=previous)
    assert _constraint_changes(cs) == [("add_constraint", CK)]