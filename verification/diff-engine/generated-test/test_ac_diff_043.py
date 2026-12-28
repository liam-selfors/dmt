# hotdocs-criterion: sha256:228dd03a8bedb9e1e0cfea4d5f4c2e7e4e288aab406aa4aff789ed9278038909
"""AC-DIFF-043 (covers R-DIFF-020): unparseable catalog checks on a dialect
whose constraint_names is false."""

import dataclasses
import importlib.util
import os
import sys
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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    bases = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            bases.append(p / slug)
        bases.append(p / "gen" / slug)
    bases.append(Path.cwd() / "gen" / slug)
    out = []
    for base in bases:
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            out.append(flat)
        elif pkg.is_file():
            out.append(pkg)
    return out


_CACHE = {}


def _load_dependency(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    candidates = _candidate_paths(slug)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file:
            real = os.path.realpath(existing_file)
            if not candidates or any(os.path.realpath(str(c)) == real for c in candidates):
                _CACHE[slug] = existing
                return existing
    if not candidates:
        pytest.fail("cannot locate dependency " + slug)
    module = load_module(str(candidates[0]), module_name)
    _CACHE[slug] = module
    return module


def _deps():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")
    return mt, dc


def _make_dialect(dc):
    class DuckdbFakeDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = dataclasses.replace(
                dc.BaseDialect.capabilities, dialect="duckdb", constraint_names=False
            )

    return DuckdbFakeDialect()


def _columns(mt):
    return [
        mt.Column(name="a", type="integer"),
        mt.Column(name="b", type="integer"),
    ]


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def _desired(mt):
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=_columns(mt),
        checks=[mt.Check(name="ck_t_1", expression="a >=> 0", enforcement="auto")],
        original_file_path="models/t.yml",
    )
    return _manifest(mt, [node], "shop")


def _catalog(mt, checks):
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=_columns(mt),
        checks=[mt.Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )
    return _manifest(mt, [node], None)


MODES = {"entity.shop.t": {"ck_t_1": "native"}}


def _run(catalog_checks):
    mt, dc = _deps()
    return diff_engine.diff(
        _desired(mt),
        _catalog(mt, catalog_checks),
        _make_dialect(dc),
        MODES,
        previous=_desired(mt),
    )


def _summary(cs):
    return [
        (field(c, "kind"), field(c, "constraint")) for c in field(cs, "changes")
    ]


def test_single_unparseable_catalog_check_is_dropped_as_dmts_own():
    cs = _run([("t_a_check", "(a >=> 1)")])
    assert _summary(cs) == [
        ("drop_constraint", "t_a_check"),
        ("add_constraint", "ck_t_1"),
    ]
    for c in field(cs, "changes"):
        assert field(c, "relation_key") == "core.t"
        assert field(c, "constraint_kind") == "check"
    assert list(field(cs, "unmanaged")) == []
    assert list(field(cs, "warnings")) == []


def test_matched_check_and_foreign_unparseable_check_left_alone():
    cs = _run([("t_a_check", "(a >=> 0)"), ("t_b_check", "(b >=> 2)")])
    assert _summary(cs) == []
    assert list(field(cs, "unmanaged")) == ["check t_b_check on core.t"]
    assert list(field(cs, "warnings")) == []


def test_more_unparseable_checks_than_previous_ones_are_left_with_warning():
    cs = _run([("t_a_check", "(a >=> 1)"), ("t_b_check", "(b >=> 2)")])
    assert _summary(cs) == [("add_constraint", "ck_t_1")]
    only = field(cs, "changes")[0]
    assert field(only, "relation_key") == "core.t"
    assert field(only, "constraint_kind") == "check"
    assert list(field(cs, "unmanaged")) == [
        "check t_a_check on core.t",
        "check t_b_check on core.t",
    ]
    assert list(field(cs, "warnings")) == [
        "checks t_a_check, t_b_check on core.t don't parse, and dmt can't tell "
        "which of them it deployed; the plan leaves them, so an old check may "
        "still be enforced"
    ]