# hotdocs-criterion: sha256:e92e8cb0cf53b5a8947d4e167070d2cc48193e4000015e55041fd553913e091b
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


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _manifest(mt, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _catalog(mt):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )


def _entity(mt, physical, checks):
    return mt.Node(
        unique_id="entity.shop.u",
        resource_type="entity",
        package="shop",
        name="u",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="integer", nullable=False)],
        checks=checks,
        physical=physical,
        original_file_path="models/u.yml",
    )


def _messages(err):
    msgs = field(err, "messages")
    return list(msgs)


def test_unknown_physical_option_raises_plan_error_prefixed_with_unique_id():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    node = _entity(mt, {"ansi": {"x": 1}}, [])
    manifest = _manifest(mt, {"entity.shop.u": node})
    dialect = dc.BaseDialect()
    assert dialect.name == "ansi"

    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(manifest, _catalog(mt), dialect)

    err = excinfo.value
    text = str(err)
    assert text.startswith("entity.shop.u")
    assert "unknown physical option x" in text
    msgs = _messages(err)
    assert msgs, "PlanError.messages is empty"
    for m in msgs:
        assert m.startswith("entity.shop.u")
    assert any("unknown physical option x" in m for m in msgs)
    assert text == "\n".join(msgs)


def test_strict_plan_with_test_enforced_check_raises_plan_error():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    node = _entity(
        mt,
        {},
        [mt.Check(name="ck_u_1", expression="id >= 0", enforcement="test")],
    )
    manifest = _manifest(mt, {"entity.shop.u": node})
    dialect = dc.BaseDialect()

    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(manifest, _catalog(mt), dialect, strict=True)

    err = excinfo.value
    text = str(err)
    assert "strict_constraints" in text
    msgs = _messages(err)
    assert msgs, "PlanError.messages is empty"
    for m in msgs:
        assert m.startswith("entity.shop.u")
    assert any("strict_constraints" in m for m in msgs)