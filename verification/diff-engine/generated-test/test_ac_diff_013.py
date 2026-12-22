# hotdocs-criterion: sha256:44ed2c499218584158109699a199c2f10b495bd805663defa55e241f3e7b38e1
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
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    pytest.fail("cannot locate dependency " + slug)


_CACHE = {}


def mt():
    if "mt" not in _CACHE:
        _CACHE["mt"] = _dep("manifest-types")
    return _CACHE["mt"]


def dc():
    if "dc" not in _CACHE:
        _CACHE["dc"] = _dep("dialect-core")
    return _CACHE["dc"]


ENTITY_ID = "entity.shop.t"
CHECK_NAME = "ck_t_status_values"
MODES = {ENTITY_ID: {CHECK_NAME: "native"}}


def _column(accepted):
    return mt().Column(name="status", type="string", nullable=True, accepted_values=list(accepted))


def _entity(accepted):
    return mt().Node(
        unique_id=ENTITY_ID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[_column(accepted)],
        checks=[],
        original_file_path="models/t.yml",
    )


def _manifest(accepted):
    return mt().Manifest(
        metadata=mt().new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={ENTITY_ID: _entity(accepted)},
    )


def _catalog(checks):
    node = mt().Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[mt().Column(name="status", type="string", nullable=True)],
        checks=[mt().Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )
    return mt().Manifest(
        metadata=mt().new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def _dialect(constraint_names):
    base_cls = dc().BaseDialect

    class FakeDialect(base_cls):
        def __init__(self):
            super().__init__()
            self.capabilities = dataclasses.replace(
                self.capabilities, constraint_names=constraint_names
            )

    return FakeDialect()


def _check_changes(change_set):
    out = []
    for c in field(change_set, "changes"):
        kind = field(c, "kind")
        if kind in ("add_constraint", "drop_constraint") or field(c, "constraint_kind") == "check":
            out.append(c)
    return out


def _name(change):
    name = field(change, "constraint")
    if name is None:
        detail = field(change, "detail") or {}
        name = detail.get("name")
    return name


def test_precondition_accepted_value_checks_rendering():
    checks = _dialect(True).accepted_value_checks(_entity(["a", "b"]))
    assert len(checks) == 1
    assert field(checks[0], "name") == CHECK_NAME
    assert field(checks[0], "expression") == "status IN ('a', 'b')"


def test_named_equivalent_check_gives_no_change():
    manifest = _manifest(["a", "b"])
    catalog = _catalog([(CHECK_NAME, "(status IN ('a', 'b'))")])
    result = diff_engine.diff(
        manifest, catalog, _dialect(True), MODES, previous=copy.deepcopy(manifest)
    )
    assert _check_changes(result) == []


def test_unnamed_equivalent_check_gives_no_change():
    manifest = _manifest(["a", "b"])
    catalog = _catalog([("t_status_check", "(status IN ('a', 'b'))")])
    result = diff_engine.diff(
        manifest, catalog, _dialect(False), MODES, previous=copy.deepcopy(manifest)
    )
    assert _check_changes(result) == []


def test_changed_expression_gives_drop_then_add():
    manifest = _manifest(["a", "b"])
    previous = _manifest(["a"])
    catalog = _catalog([(CHECK_NAME, "(status IN ('a'))")])
    result = diff_engine.diff(manifest, catalog, _dialect(True), MODES, previous=previous)
    changes = _check_changes(result)
    summary = [(field(c, "kind"), _name(c)) for c in changes]
    assert summary == [
        ("drop_constraint", CHECK_NAME),
        ("add_constraint", CHECK_NAME),
    ]


def test_empty_catalog_checks_gives_one_add():
    manifest = _manifest(["a", "b"])
    catalog = _catalog([])
    result = diff_engine.diff(
        manifest, catalog, _dialect(True), MODES, previous=copy.deepcopy(manifest)
    )
    changes = _check_changes(result)
    assert len(changes) == 1
    assert field(changes[0], "kind") == "add_constraint"
    assert _name(changes[0]) == CHECK_NAME