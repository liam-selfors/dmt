# hotdocs-criterion: sha256:0b47bc7915c2462817e093fb61f38277642ad3566a16863dc3c786e5233dab03
"""AC-PLAN-023: a rebuild forced by an unsupported drop_constraint that only
widens a check is classified safe (R-PLAN-016)."""

import copy
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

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
    starts.append(Path(os.getcwd()).resolve() / "x")
    starts.append(Path(__file__).resolve())
    for start in starts:
        for p in start.parents:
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
    raise RuntimeError("cannot locate dependency " + slug)


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _CACHE[slug] = existing
        return existing
    module = load_module(str(_dep_path(slug)), module_name)
    _CACHE[slug] = module
    return module


def _lake_class():
    dc = _dep("dialect-core")
    base_caps = getattr(dc.BaseDialect, "capabilities", None)
    if not dataclasses.is_dataclass(base_caps):
        base_caps = dc.BaseDialect().capabilities
    lake_caps = dataclasses.replace(base_caps, dialect="lake", constraint_names=False)

    class Lake(dc.BaseDialect):
        name = "lake"
        variant = None
        capabilities = lake_caps

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.name = "lake"
                self.variant = None
                self.capabilities = lake_caps
            except AttributeError:
                pass

        def drop_constraint(self, n, kind, name):
            raise dc.UnsupportedOperation("drop_constraint is not supported on lake")

    return Lake


def _manifest(with_note=False):
    mt = _dep("manifest-types")
    columns = [
        mt.Column(name="id", type="integer"),
        mt.Column(name="kind", type="string", accepted_values=["a", "b", "c"]),
    ]
    if with_note:
        columns.append(mt.Column(name="note", type="string", nullable=True))
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        description="the t table" if with_note else "",
        columns=columns,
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


def _catalog():
    mt = _dep("manifest-types")
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", meta={"physical_type": "INTEGER"}),
            mt.Column(name="kind", type="string", meta={"physical_type": "VARCHAR"}),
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


def test_widening_rebuild_is_safe():
    Lake = _lake_class()
    manifest = _manifest()
    catalog = _catalog()
    p = migration_planner.plan(copy.deepcopy(manifest), copy.deepcopy(catalog), Lake())

    steps = list(field(p, "steps"))
    assert steps, "expected rebuild steps"
    for step in steps:
        assert field(step, "kind") == "rebuild_table"
        assert field(step, "classification") == "safe"
    assert field(p, "has_destructive") is False

    summary = field(p, "summary")
    assert field(summary, "safe") == 1
    assert field(summary, "destructive") == 0

    enforcement = field(p, "enforcement")
    modes = enforcement["entity.shop.t"]
    expected_dialect = Lake()
    expected_dialect.bind(copy.deepcopy(manifest))
    expected_sql = expected_dialect.rebuild_table(
        copy.deepcopy(catalog.nodes["table.core.t"]),
        copy.deepcopy(manifest.nodes["entity.shop.t"]),
        dict(modes),
    )
    assert [field(s, "sql") for s in steps] == list(expected_sql)

    warnings = list(field(p, "warnings"))
    assert any(
        "core.t" in w and "drop_constraint not supported on lake" in w for w in warnings
    ), warnings


def test_widening_rebuild_with_new_column_and_comment_is_safe():
    Lake = _lake_class()
    manifest = _manifest(with_note=True)
    catalog = _catalog()
    p = migration_planner.plan(manifest, catalog, Lake())

    steps = list(field(p, "steps"))
    rebuilds = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuilds, "expected rebuild steps"
    for step in rebuilds:
        assert field(step, "classification") == "safe"
    assert field(p, "has_destructive") is False