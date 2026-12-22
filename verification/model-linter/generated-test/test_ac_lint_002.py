# hotdocs-criterion: sha256:043eab05f9a0776541046ef24a1539655d5f8e0c035e3211f8a108c581023fd3
import importlib.util
import os
import sys
from pathlib import Path

import model_linter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name):
    return {
        "name": name,
        "type": "bigint",
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "a column",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _entity(name):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "entity " + name,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("BadCol")],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def test_ac_lint_002_findings_sorted_by_node_column_rule():
    mt = _load_manifest_types()
    manifest_dict = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": mt.dmt_version(),
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        # b deliberately declared before a
        "nodes": {
            "entity.shop.b": _entity("b"),
            "entity.shop.a": _entity("a"),
        },
    }
    manifest = mt.manifest_from_dict(manifest_dict)

    config = {"rules": {"require-description": "off"}}
    findings = model_linter.lint(manifest, config)

    got = [
        (field(f, "node"), field(f, "column"), field(f, "rule"))
        for f in findings
    ]
    assert got == [
        ("entity.shop.a", None, "require-primary-key"),
        ("entity.shop.a", "BadCol", "naming-convention"),
        ("entity.shop.b", None, "require-primary-key"),
        ("entity.shop.b", "BadCol", "naming-convention"),
    ]