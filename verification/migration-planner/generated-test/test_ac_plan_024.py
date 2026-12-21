# hotdocs-criterion: sha256:36413ee4d9198c334be810a5e568520f05a3f2396b67b04ed13b12cb3bc9e485
"""AC-PLAN-024: rebuilds that are not pure check widenings stay destructive (R-PLAN-016)."""

import dataclasses
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_package(path, module_name):
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=[str(Path(path).parent)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_bases(slug):
    """Directories that may hold <slug>/ for a dependency."""
    roots = []
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve().parent)
    except Exception:
        pass
    starts.append(Path.cwd().resolve())
    starts.append(Path(__file__).resolve().parent)
    for start in starts:
        for p in [start] + list(start.parents):
            for cand in (p, p / "gen"):
                if cand not in roots:
                    roots.append(cand)
    bases = []
    for r in roots:
        b = r / slug
        if b.is_dir():
            bases.append(b)
    return bases


def _module_matches(mod, required):
    return isinstance(mod, types.ModuleType) and all(hasattr(mod, a) for a in required)


def _find_loaded(module_name, required):
    existing = sys.modules.get(module_name)
    if _module_matches(existing, required):
        return existing
    for value in list(vars(migration_planner).values()):
        if _module_matches(value, required):
            return value
    for value in list(sys.modules.values()):
        if _module_matches(value, required):
            return value
    return None


def _load_dependency(slug, required):
    module_name = slug.replace("-", "_")
    for base in _candidate_bases(slug):
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path, is_pkg = flat, False
        elif pkg.is_file():
            path, is_pkg = pkg, True
        else:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        if is_pkg:
            return _load_package(str(path), module_name)
        return load_module(str(path), module_name)
    found = _find_loaded(module_name, required)
    if found is not None:
        return found
    raise RuntimeError("cannot locate dependency " + repr(slug))


@pytest.fixture(scope="module")
def deps():
    mt = _load_dependency("manifest-types", ("Manifest", "Node", "Column", "Check", "new_metadata"))
    dc = _load_dependency("dialect-core", ("BaseDialect", "UnsupportedOperation"))
    return mt, dc


def _make_dialect(dc):
    class LakeDialect(dc.BaseDialect):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            try:
                self.name = "lake"
            except AttributeError:
                pass
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", constraint_names=False
            )

        def drop_constraint(self, n, kind, name):
            raise dc.UnsupportedOperation("drop_constraint is not supported on lake")

    return LakeDialect()


def _column(mt, name, type_, accepted_values=None, physical=None):
    meta = {"physical_type": physical} if physical else {}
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


def _node(mt, unique_id, resource_type, package, columns, checks, original_file_path):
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


def _catalog(mt):
    node = _node(
        mt,
        "table.core.t",
        "table",
        None,
        [
            _column(mt, "id", "integer", physical="INTEGER"),
            _column(mt, "kind", "string", physical="VARCHAR"),
        ],
        [mt.Check(name="t_kind_check", expression="(kind IN ('a', 'b'))", enforcement="auto")],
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


def _manifest(mt, accepted_values, include_id=True, extra_checks=None):
    columns = []
    if include_id:
        columns.append(_column(mt, "id", "integer"))
    columns.append(_column(mt, "kind", "string", accepted_values=accepted_values))
    node = _node(
        mt,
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


CASES = {
    "narrowed": lambda mt: _manifest(mt, ["a"]),
    "not_a_superset": lambda mt: _manifest(mt, ["a", "c"]),
    "check_only_dropped": lambda mt: _manifest(mt, None),
    "widened_and_column_dropped": lambda mt: _manifest(mt, ["a", "b", "c"], include_id=False),
    "widened_and_new_check": lambda mt: _manifest(
        mt,
        ["a", "b", "c"],
        extra_checks=[mt.Check(name="t_id_check", expression="id > 0", enforcement="auto")],
    ),
}


@pytest.mark.parametrize("case", list(CASES))
def test_non_widening_rebuild_is_destructive(case, deps):
    mt, dc = deps
    manifest = CASES[case](mt)
    catalog = _catalog(mt)
    dialect = _make_dialect(dc)

    p = migration_planner.plan(manifest, catalog, dialect)

    steps = list(field(p, "steps"))
    rebuild_steps = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild_steps, (
        "expected a rebuild_table step for case "
        + repr(case)
        + ", got kinds "
        + repr([field(s, "kind") for s in steps])
    )
    for s in rebuild_steps:
        assert field(s, "classification") == "destructive", (
            "rebuild_table step classified "
            + repr(field(s, "classification"))
            + " in case "
            + repr(case)
        )
    assert field(p, "has_destructive") is True