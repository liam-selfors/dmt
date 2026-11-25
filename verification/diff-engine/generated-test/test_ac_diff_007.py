# hotdocs-criterion: sha256:b3cf4105f19b0e40705909c2801255d886ec073ab9a78120ec904c0a5249a488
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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    seen = []
    roots = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            roots.append(p)
        roots.append(p / "gen")
    roots.append(Path(os.getcwd()).resolve() / "gen")
    roots.append(Path(__file__).resolve().parent)
    for p in Path(__file__).resolve().parents:
        roots.append(p / "gen")
    for root in roots:
        base = root / slug
        for path in (base / (module_name + ".py"), base / module_name / "__init__.py"):
            if path not in seen:
                seen.append(path)
    return seen


def _dep(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    for path in _candidate_paths(slug):
        if path.is_file():
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                        return existing
                except OSError:
                    pass
            return load_module(str(path), module_name)
    pytest.fail("could not locate dependency " + slug)


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _columns(mt):
    return [
        mt.Column(name="amount", type="decimal(10,2)", nullable=True,
                  meta={"physical_type": "DECIMAL(10,2)"}),
    ]


def _entity(mt, checks):
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=_columns(mt),
        checks=checks,
        original_file_path="models/t.yml",
    )


def _manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def _catalog(mt, checks):
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=_columns(mt),
        checks=checks,
        original_file_path=None,
    )
    return _manifest(mt, [node], project_name=None)


def _dialect(dc, constraint_names):
    d = dc.BaseDialect()
    d.capabilities = dataclasses.replace(d.capabilities, constraint_names=constraint_names)
    return d


def _check_changes(changeset, names):
    out = []
    for ch in field(changeset, "changes"):
        kind = field(ch, "kind")
        if kind not in ("add_constraint", "drop_constraint"):
            continue
        ckind = field(ch, "constraint_kind")
        cname = field(ch, "constraint")
        detail = field(ch, "detail") or {}
        if cname is None and isinstance(detail, dict):
            cname = detail.get("name")
        if ckind == "check" or cname in names:
            out.append((kind, cname))
    return out


def test_ac_diff_007_checks_matched_by_name_or_expression():
    mt = _dep("manifest-types", "Manifest")
    dc = _dep("dialect-core", "BaseDialect")
    modes = {"entity.shop.t": {"ck_t_1": "native"}}

    # Case 1: constraint_names true, previous holds same name with a different expression.
    desired = _manifest(mt, [_entity(mt, [mt.Check(name="ck_t_1", expression="amount >= 0")])])
    previous = _manifest(mt, [_entity(mt, [mt.Check(name="ck_t_1", expression="amount > 0")])])
    catalog = _catalog(mt, [mt.Check(name="ck_t_1", expression="(amount > 0)")])
    cs1 = diff_engine.diff(desired, catalog, _dialect(dc, True), modes, previous=previous)
    got1 = _check_changes(cs1, {"ck_t_1"})
    assert [k for k, _ in got1] == ["drop_constraint", "add_constraint"], got1
    for _, name in got1:
        assert name == "ck_t_1", got1

    # Case 2: constraint_names false, catalog holds a platform-named check with the same expression.
    desired2 = _manifest(mt, [_entity(mt, [mt.Check(name="ck_t_1", expression="amount >= 0")])])
    catalog2 = _catalog(mt, [mt.Check(name="t_amount_check", expression="(amount >= 0)")])
    cs2 = diff_engine.diff(desired2, catalog2, _dialect(dc, False), modes)
    got2 = _check_changes(cs2, {"ck_t_1", "t_amount_check"})
    assert got2 == [], got2