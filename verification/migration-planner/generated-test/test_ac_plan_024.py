# hotdocs-criterion: sha256:ff35b6551f8bdf690a11c9b1635f756437b41ad92f279cffea2f11482edd7364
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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    here = Path(migration_planner.__file__).resolve()
    bases = []
    for parent in here.parents:
        if parent.name == "gen":
            bases.append(parent / slug)
        bases.append(parent / "gen" / slug)
    out = []
    for base in bases:
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            out.append(flat)
        elif pkg.is_file():
            out.append(pkg)
    return out


_DEPS = {}


def _dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    paths = _candidate_paths(slug)
    if existing is not None and getattr(existing, "__file__", None):
        if not paths or any(
            os.path.realpath(existing.__file__) == os.path.realpath(str(p)) for p in paths
        ):
            _DEPS[slug] = existing
            return existing
    if not paths:
        raise RuntimeError("cannot locate dependency " + slug)
    mod = load_module(str(paths[0]), module_name)
    _DEPS[slug] = mod
    return mod


def _make_lake():
    dialect_core = _dep("dialect-core")
    BaseDialect = dialect_core.BaseDialect
    UnsupportedOperation = dialect_core.UnsupportedOperation
    base_caps = getattr(BaseDialect, "capabilities", None)
    if base_caps is None or not dataclasses.is_dataclass(base_caps):
        base_caps = BaseDialect().capabilities
    lake_caps = dataclasses.replace(base_caps, dialect="lake", constraint_names=False)

    class Lake(BaseDialect):
        name = "lake"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = lake_caps

        def drop_constraint(self, n, kind, name):
            raise UnsupportedOperation("drop_constraint is not supported on lake")

    Lake.capabilities = lake_caps
    return Lake()


def _catalog():
    mt = _dep("manifest-types")
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="id", type="integer", nullable=True),
            mt.Column(name="kind", type="string", nullable=True),
        ],
        checks=[mt.Check(name="t_kind_check", expression="(kind IN ('a', 'b'))")],
        original_file_path=None,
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
    mt = _dep("manifest-types")
    columns = []
    if include_id:
        columns.append(mt.Column(name="id", type="integer", nullable=True))
    columns.append(
        mt.Column(name="kind", type="string", nullable=True, accepted_values=accepted_values)
    )
    checks = []
    for name, expr in extra_checks or []:
        checks.append(mt.Check(name=name, expression=expr))
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=columns,
        checks=checks,
        original_file_path="models/t.yml",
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
    "narrowed_to_a": lambda: _manifest(["a"]),
    "a_and_c": lambda: _manifest(["a", "c"]),
    "check_only_dropped": lambda: _manifest(None),
    "widened_but_id_left_out": lambda: _manifest(["a", "b", "c"], include_id=False),
    "widened_with_new_check": lambda: _manifest(
        ["a", "b", "c"], extra_checks=[("ck_t_id", "id > 0")]
    ),
}

CASE_NAMES = sorted(CASES)


@pytest.mark.parametrize("case", CASE_NAMES)
def test_ac_plan_024_lake_rebuilds_stay_destructive(case):
    manifest = CASES[case]()
    catalog = _catalog()
    dialect = _make_lake()
    p = migration_planner.plan(manifest, catalog, dialect)

    steps = list(field(p, "steps"))
    rebuild_steps = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild_steps, (case, [(field(s, "kind"), field(s, "sql")) for s in steps])
    for s in rebuild_steps:
        assert field(s, "classification") == "destructive", (case, field(s, "sql"))
    assert field(p, "has_destructive") is True, case