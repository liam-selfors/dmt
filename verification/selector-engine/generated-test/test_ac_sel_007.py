# hotdocs-criterion: sha256:bb0885527cdeedc085ba8d97fa127c98f87189ed5460841c37f01ca3f6784715
import importlib.util
import sys
from pathlib import Path

import selector_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(
        p for p in Path(selector_engine.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _node(name, package="shop", tags=None):
    return {
        "unique_id": "entity." + package + "." + name,
        "resource_type": "entity",
        "package": package,
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": list(tags or []),
        "owner": None,
        "meta": {},
        "columns": [],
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


def _manifest():
    manifest_types = _load_manifest_types()
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": _node("customer", tags=["core"]),
            "entity.shop.orders": _node("orders", tags=["sales"]),
        },
    }
    return manifest_types.manifest_from_dict(d)


def test_ac_sel_007_unmatched_atom_contributes_empty_set():
    manifest = _manifest()
    result = selector_engine.select(manifest, ["tag:nothing customer"])
    assert list(result) == ["entity.shop.customer"]