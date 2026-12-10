# hotdocs-criterion: sha256:1279df2295114c816f55fe1b8417946cef2a4e2a288e4e9c635bfb52d4e490e1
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


def _node(mt, unique_id, resource_type, name, schema, source_name=None):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package="p",
        name=name,
        database=None,
        schema=schema,
        source_name=source_name,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt, nodes):
    return mt.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def _populated_manifest(mt):
    # Insert in non-sorted order so the implementation must sort by unique id.
    nodes = [
        _node(mt, "source.p.erp.x", "source", "x", "erp", source_name="erp"),
        _node(mt, "entity.p.c", "entity", "c", "sales"),
        _node(mt, "entity.p.b", "entity", "b", "core"),
        _node(mt, "entity.p.a", "entity", "a", "Core"),
    ]
    return _manifest(mt, nodes)


def test_schemas_for_with_extra_dedups_case_insensitively_and_sorts():
    mt = _manifest_types()
    manifest = _populated_manifest(mt)
    result = catalog_introspector.schemas_for(manifest, extra=["audit", "SALES"])
    assert list(result) == ["audit", "Core", "sales"]


def test_schemas_for_with_extra_none_excludes_sources():
    mt = _manifest_types()
    manifest = _populated_manifest(mt)
    result = catalog_introspector.schemas_for(manifest, extra=None)
    assert list(result) == ["Core", "sales"]


def test_schemas_for_empty_manifest_sorts_extra_case_insensitively():
    mt = _manifest_types()
    manifest = _manifest(mt, [])
    result = catalog_introspector.schemas_for(manifest, extra=["z", "A"])
    assert list(result) == ["A", "z"]