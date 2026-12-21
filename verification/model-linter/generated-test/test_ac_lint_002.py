# hotdocs-criterion: sha256:ae7e731d018e11af49a7f342857e6adcc7a3ecc7561fd729eef8756a012082a3
import importlib.util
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
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name):
    return {
        "name": name,
        "type": "bigint",
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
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
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        # b declared before a on purpose: output must still be sorted
        "nodes": {
            "entity.shop.b": _entity("b"),
            "entity.shop.a": _entity("a"),
        },
    }
    manifest = mt.manifest_from_dict(manifest_dict)

    config = {
        "rules": {
            "require-primary-key": "error",
            "naming-convention": "warn",
            "require-description": "off",
            "no-reserved-words": "off",
            "pii-classification": "off",
            "fk-type-match": "off",
            "fk-index": "off",
            "max-columns": "off",
            "require-owner": "off",
        }
    }

    findings = model_linter.lint(manifest, config)

    actual = [
        (field(f, "node"), field(f, "column"), field(f, "rule"))
        for f in findings
    ]
    expected = [
        ("entity.shop.a", None, "require-primary-key"),
        ("entity.shop.a", "BadCol", "naming-convention"),
        ("entity.shop.b", None, "require-primary-key"),
        ("entity.shop.b", "BadCol", "naming-convention"),
    ]
    assert actual == expected