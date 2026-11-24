# hotdocs-criterion: sha256:31d2906663455d10241dc1785a2fdf0fcd6c72c589c4f6822cecc81bd5b8108a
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
        "description": "Entity " + name + " for ordering test",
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


def test_findings_sorted_by_node_then_column_then_rule():
    mt = _load_manifest_types()
    nodes = {}
    nodes["entity.shop.b"] = _entity("b")
    nodes["entity.shop.a"] = _entity("a")
    manifest_dict = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    manifest = mt.manifest_from_dict(manifest_dict)

    findings = model_linter.lint(manifest)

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