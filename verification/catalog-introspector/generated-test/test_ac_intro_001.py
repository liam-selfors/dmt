# hotdocs-criterion: sha256:5ed5b2ff915b33cf9ce11d137bcfd9c11e118908d8451649edbc183ce74e7a3d
import importlib.util
import sys
from pathlib import Path

import catalog_introspector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class DualAccess(dict):
    """A dict that also exposes its keys as attributes."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)


def _load_manifest_types():
    try:
        gen = next(
            p for p in Path(catalog_introspector.__file__).resolve().parents
            if p.name == "gen"
        )
    except StopIteration:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    try:
        return load_module(str(path), "manifest_types")
    except Exception:
        return None


def _node_dict(unique_id, resource_type, name, schema, source_name=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "p",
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


def _manifest_dict(node_dicts):
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "p",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in node_dicts},
    }


def _build_manifest(node_dicts):
    d = _manifest_dict(node_dicts)
    mt = _load_manifest_types()
    if mt is not None and hasattr(mt, "manifest_from_dict"):
        try:
            return mt.manifest_from_dict(d)
        except Exception:
            pass
    nodes = {uid: DualAccess(n) for uid, n in d["nodes"].items()}
    m = DualAccess(d)
    m["nodes"] = nodes
    return m


def _sample_nodes():
    # Inserted out of unique-id order on purpose.
    return [
        _node_dict("entity.p.c", "entity", "c", "sales"),
        _node_dict("source.p.erp.x", "source", "x", "erp", source_name="erp"),
        _node_dict("entity.p.b", "entity", "b", "core"),
        _node_dict("entity.p.a", "entity", "a", "Core"),
    ]


def test_schemas_for_with_extra_dedupes_case_insensitively_and_sorts():
    manifest = _build_manifest(_sample_nodes())
    result = catalog_introspector.schemas_for(manifest, extra=["audit", "SALES"])
    assert list(result) == ["audit", "Core", "sales"]


def test_schemas_for_with_extra_none_excludes_sources():
    manifest = _build_manifest(_sample_nodes())
    result = catalog_introspector.schemas_for(manifest, extra=None)
    assert list(result) == ["Core", "sales"]


def test_schemas_for_empty_manifest_sorts_extras_case_insensitively():
    manifest = _build_manifest([])
    result = catalog_introspector.schemas_for(manifest, extra=["z", "A"])
    assert list(result) == ["A", "z"]