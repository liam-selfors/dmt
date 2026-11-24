# hotdocs-criterion: sha256:93340620da5248ac924691a3b965a2bb9166b0b3ece416954fe2767f7700d6d6
import importlib.util
import os
import sys
from pathlib import Path

import catalog_introspector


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
        p for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node(unique_id, resource_type, package, name, schema, source_name=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": source_name,
        "description": "",
        "subject_area": None,
        "tags": [],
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


def _manifest(nodes):
    mt = _manifest_types()
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "p",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }
    return mt.manifest_from_dict(d)


def _sample_manifest():
    return _manifest([
        _node("entity.p.a", "entity", "p", "a", "Core"),
        _node("entity.p.b", "entity", "p", "b", "core"),
        _node("entity.p.c", "entity", "p", "c", "sales"),
        _node("source.p.erp.x", "source", "p", "x", "erp", source_name="erp"),
    ])


def test_schemas_for_with_extra_dedupes_case_insensitively_and_sorts():
    manifest = _sample_manifest()
    result = catalog_introspector.schemas_for(manifest, extra=["audit", "SALES"])
    assert list(result) == ["audit", "Core", "sales"]


def test_schemas_for_with_extra_none_excludes_sources():
    manifest = _sample_manifest()
    result = catalog_introspector.schemas_for(manifest, extra=None)
    assert list(result) == ["Core", "sales"]


def test_schemas_for_empty_manifest_sorts_extra():
    manifest = _manifest([])
    result = catalog_introspector.schemas_for(manifest, extra=["z", "A"])
    assert list(result) == ["A", "z"]