# hotdocs-criterion: sha256:2798aec378fe2618d20f1ca38e9b738ff412c5f1efbf021f6d20b4166c9adb8a
import copy
import dataclasses
import importlib.util
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    dirs = []
    starts = [Path(diff_engine.__file__).resolve(), Path(__file__).resolve(), Path.cwd().resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in dirs:
                dirs.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    return dirs


def _dep(slug):
    module_name = slug.replace("-", "_")
    tried = []
    for gen in _gen_dirs():
        for folder in (slug, "comp-" + slug):
            base = gen / folder
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            for path in (flat, pkg):
                tried.append(str(path))
                if path.is_file():
                    existing = sys.modules.get(module_name)
                    if existing is not None:
                        existing_file = getattr(existing, "__file__", None)
                        if existing_file and Path(existing_file).resolve() == path.resolve():
                            return existing
                    return load_module(str(path), module_name)
    raise AssertionError("dependency " + slug + " not found; tried " + repr(tried))


def make_dialect(dc, constraint_names):
    d = dc.BaseDialect()
    caps = dataclasses.replace(copy.deepcopy(d.capabilities), constraint_names=constraint_names)
    try:
        d.capabilities = caps
    except AttributeError:
        class _D(dc.BaseDialect):
            capabilities = caps
        d = _D()
    assert field(d.capabilities, "constraint_names") is constraint_names
    return d


def entity(mt, checks):
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[mt.Column(name="amount", type="integer", nullable=True)],
        checks=checks,
        original_file_path="models/t.yml",
    )


def catalog_table(mt, checks):
    return mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[mt.Column(name="amount", type="integer", nullable=True,
                           meta={"physical_type": "INTEGER"})],
        checks=checks,
        original_file_path=None,
    )


def manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def constraint_changes(cs):
    return [c for c in field(cs, "changes")
            if field(c, "kind") in ("drop_constraint", "add_constraint")]


def test_ac_diff_007_check_matching_by_name_and_by_expression():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    # First: constraint_names true, name match with a non-equivalent expression.
    d1 = make_dialect(dc, True)
    desired = manifest(mt, [entity(mt, [mt.Check(name="ck_t_1", expression="amount >= 0")])])
    previous = manifest(mt, [entity(mt, [mt.Check(name="ck_t_1", expression="amount > 0")])])
    catalog = manifest(mt, [catalog_table(mt, [mt.Check(name="ck_t_1", expression="(amount > 0)")])],
                       project_name=None)
    modes = {"entity.shop.t": {"ck_t_1": "native"}}

    cs1 = diff_engine.diff(desired, catalog, d1, modes, previous=previous)
    changes1 = constraint_changes(cs1)
    assert [field(c, "kind") for c in changes1] == ["drop_constraint", "add_constraint"], changes1
    drop, add = changes1
    assert field(drop, "detail")["name"] == "ck_t_1"
    assert field(add, "constraint") == "ck_t_1"

    # Second: constraint_names false, matched by equivalent expression.
    d2 = make_dialect(dc, False)
    desired2 = manifest(mt, [entity(mt, [mt.Check(name="ck_t_1", expression="amount >= 0")])])
    catalog2 = manifest(mt, [catalog_table(mt, [mt.Check(name="t_amount_check",
                                                         expression="(amount >= 0)")])],
                        project_name=None)
    cs2 = diff_engine.diff(desired2, catalog2, d2, modes)
    assert constraint_changes(cs2) == [], field(cs2, "changes")