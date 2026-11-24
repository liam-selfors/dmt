# hotdocs-criterion: sha256:d3dfd41696128ab6a1fd061a5d0bbcd9160ca9c7b1959b0b23005770668de5e2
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
    gen = next(
        p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _node(name):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "entity " + name + " described",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "BadCol",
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
        ],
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
    manifest_dict = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.b": _node("b"),
            "entity.shop.a": _node("a"),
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
        (field(f, "node"), field(f, "column"), field(f, "rule")) for f in findings
    ]
    expected = [
        ("entity.shop.a", None, "require-primary-key"),
        ("entity.shop.a", "BadCol", "naming-convention"),
        ("entity.shop.b", None, "require-primary-key"),
        ("entity.shop.b", "BadCol", "naming-convention"),
    ]
    assert actual == expected