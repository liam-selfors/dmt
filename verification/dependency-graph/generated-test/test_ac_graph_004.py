import dependency_graph

import importlib.util
import os
import sys
from pathlib import Path


def _tool_root():
    here = Path(os.path.abspath(dependency_graph.__file__)).parent
    for p in [here] + list(here.parents):
        if p.name == "gen":
            return p.parent
    raise RuntimeError("could not locate gen directory above module under test")


def _load_manifest_types():
    root = _tool_root()
    base = root / "gen" / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    path = flat if flat.exists() else pkg
    module_name = "manifest_types"
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _fk(name, ref):
    return {
        "name": name,
        "columns": ["ref_id"],
        "ref_unique_id": ref,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, fks):
    return {
        "unique_id": "entity.s." + name,
        "resource_type": "entity",
        "package": "s",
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
            {"name": "id", "type": "bigint", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "ref_id", "type": "bigint", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
        ],
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": fks,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    nodes = {
        "entity.s.x": _node("x", [_fk("fk_x_y", "entity.s.y"),
                                  _fk("fk_x_z", "entity.s.z")]),
        "entity.s.y": _node("y", [_fk("fk_y_x", "entity.s.x")]),
        "entity.s.z": _node("z", []),
        "entity.s.v": _node("v", [_fk("fk_v_v", "entity.s.v")]),
    }
    return {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z",
                     "invocation_id": "test-invocation"},
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def test_cyclic_foreign_keys_returns_sorted_scc_members_excluding_self_refs():
    mt = _load_manifest_types()
    manifest = mt.manifest_from_dict(_manifest_dict())

    result = dependency_graph.cyclic_foreign_keys(manifest)

    assert isinstance(result, list)
    assert all(isinstance(e, tuple) for e in result), result
    assert result == [("entity.s.x", "fk_x_y"), ("entity.s.y", "fk_y_x")]