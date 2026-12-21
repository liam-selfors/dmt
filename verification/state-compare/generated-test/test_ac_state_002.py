# hotdocs-criterion: sha256:c7320c1bfefbe4cb5726d93f3a9624d2497fa3e93829cacc66cd597bf95b98c3
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import state_compare


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(
        p for p in Path(state_compare.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), "manifest_types")


def _node_dict(unique_id, name):
    return {
        "unique_id": unique_id,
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
                "name": "customer_id",
                "type": "bigint",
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
        "primary_key": {
            "name": "pk_" + name,
            "columns": ["customer_id"],
            "enforcement": "auto",
        },
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def test_ac_state_002_load_state_reads_manifest_or_raises(tmp_path):
    mt = _manifest_types()

    manifest_dict = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "prod",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": _node_dict("entity.shop.customer", "customer"),
        },
    }
    manifest = mt.manifest_from_dict(manifest_dict)

    prod = tmp_path / "prod"
    prod.mkdir()
    mt.write_manifest(manifest, str(prod / "manifest.json"))

    empty = tmp_path / "empty"
    empty.mkdir()

    loaded = state_compare.load_state(str(prod))
    assert loaded == manifest or mt.manifest_to_dict(loaded) == mt.manifest_to_dict(
        manifest
    )
    assert field(loaded, "project_name") == "shop"
    assert list(field(loaded, "nodes").keys()) == ["entity.shop.customer"]

    with pytest.raises(mt.ManifestFormatError):
        state_compare.load_state(str(empty))