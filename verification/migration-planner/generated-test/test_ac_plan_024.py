# hotdocs-criterion: sha256:4cabd38e859bfcca476eee528219d31b44b76218aa527cf84abdeb85326fb5d7
import dataclasses
import importlib.util
import os
import sys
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


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        chain = [start] + list(start.parents)
        for p in chain:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dep_path(slug)
    if existing is not None and getattr(existing, "__file__", None):
        if path is None:
            return existing
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    if path is None:
        pytest.fail("cannot locate dependency " + slug)
    return load_module(str(path), module_name)


_DEPS = {}


def _deps():
    if not _DEPS:
        _DEPS["mt"] = _load_dep("manifest-types")
        _DEPS["dc"] = _load_dep("dialect-core")
    return _DEPS["mt"], _DEPS["dc"]


def _make_dialect():
    _, dc = _deps()

    class LakeDialect(dc.BaseDialect):
        name = "lake"

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", constraint_names=False
            )

        def drop_constraint(self, n, kind, name):
            raise dc.UnsupportedOperation("drop_constraint is not supported on lake")

    return LakeDialect()


def _node(unique_id, resource_type, package, columns, checks, original_file_path):
    mt, _ = _deps()
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=checks,
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def _column(name, type_, accepted_values=None, physical=None):
    mt, _ = _deps()
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return mt.Column(
        name=name,
        type=type_,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=accepted_values,
        meta=meta,
        renamed_from=None,
    )


def _check(name, expression):
    mt, _ = _deps()
    return mt.Check(name=name, expression=expression, enforcement="auto")


def _catalog():
    mt, _ = _deps()
    node = _node(
        "table.core.t",
        "table",
        None,
        [
            _column("id", "integer", physical="INTEGER"),
            _column("kind", "string", physical="VARCHAR"),
        ],
        [_check("t_kind_check", "(kind IN ('a', 'b'))")],
        None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def _manifest(accepted_values, include_id=True, extra_checks=None):
    mt, _ = _deps()
    columns = []
    if include_id:
        columns.append(_column("id", "integer"))
    columns.append(_column("kind", "string", accepted_values=accepted_values))
    node = _node(
        "entity.shop.t",
        "entity",
        "shop",
        columns,
        list(extra_checks or []),
        "models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


def _build_case(case):
    if case == "narrow_to_a":
        return _manifest(["a"])
    if case == "a_and_c":
        return _manifest(["a", "c"])
    if case == "drop_accepted_values":
        return _manifest(None)
    if case == "widen_and_drop_id":
        return _manifest(["a", "b", "c"], include_id=False)
    if case == "widen_and_new_check":
        return _manifest(["a", "b", "c"], extra_checks=[_check("t_id_check", "id > 0")])
    raise AssertionError("unknown case " + case)


CASES = [
    "narrow_to_a",
    "a_and_c",
    "drop_accepted_values",
    "widen_and_drop_id",
    "widen_and_new_check",
]


@pytest.mark.parametrize("case", CASES)
def test_ac_plan_024_rebuild_not_widening_only_is_destructive(case):
    manifest = _build_case(case)
    catalog = _catalog()
    dialect = _make_dialect()

    p = migration_planner.plan(manifest, catalog, dialect)

    steps = list(field(p, "steps"))
    rebuild_steps = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild_steps, "expected at least one rebuild_table step for " + case
    for s in rebuild_steps:
        assert field(s, "classification") == "destructive", (
            case + ": rebuild step classified " + repr(field(s, "classification"))
        )
    assert field(p, "has_destructive") is True