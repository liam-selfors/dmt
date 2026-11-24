# hotdocs-criterion: sha256:ba3d2f752a69887b4608c3841c8e98c7b219184ce7156e97d62ddaf8bf1b37a4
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


def _load_dep(slug):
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


def _node(name, physical=None, checks=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "id",
                "type": "integer",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            }
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": checks or [],
        "indexes": [],
        "physical": physical or {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _manifest(mt, nodes, project_name="shop"):
    return mt.manifest_from_dict(
        {
            "metadata": _metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {field(n, "unique_id") if False else n["unique_id"]: n for n in nodes},
        }
    )


def _messages(exc):
    msgs = getattr(exc, "messages", None)
    if msgs is None:
        msgs = str(exc).split("\n")
    return list(msgs)


def test_ac_plan_001_physical_and_strict_errors_raise_plan_error():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    # Unknown physical option for the dialect
    manifest = _manifest(mt, [_node("u", physical={"ansi": {"x": 1}})])
    catalog = _manifest(mt, [], project_name=None)
    dialect = dc.BaseDialect()
    assert dialect.name == "ansi"

    with pytest.raises(migration_planner.PlanError) as info:
        migration_planner.plan(manifest, catalog, dialect)
    msgs = _messages(info.value)
    assert any(
        m.startswith("entity.shop.u") and "unknown physical option x" in m for m in msgs
    ), msgs
    assert "unknown physical option x" in str(info.value)

    # strict=True with a check whose enforcement is test
    manifest2 = _manifest(
        mt,
        [
            _node(
                "u",
                checks=[{"name": "ck_u_1", "expression": "id >= 0", "enforcement": "test"}],
            )
        ],
    )
    catalog2 = _manifest(mt, [], project_name=None)
    dialect2 = dc.BaseDialect()

    with pytest.raises(migration_planner.PlanError) as info2:
        migration_planner.plan(manifest2, catalog2, dialect2, strict=True)
    msgs2 = _messages(info2.value)
    assert any("strict_constraints" in m for m in msgs2), msgs2
    assert all(m.startswith("entity.shop.u") for m in msgs2 if m), msgs2