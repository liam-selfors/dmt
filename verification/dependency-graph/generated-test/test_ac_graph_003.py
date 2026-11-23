# hotdocs-criterion: sha256:874282d6aa196dfb50b288c1815b5e90ba442d07647977a99d757a75c5ad593f
import importlib.util
import sys
from pathlib import Path

import dependency_graph


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dependency_graph.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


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


def _node(name, refs):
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
        "columns": [],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [
            _fk("fk_" + name + "_" + str(i), "entity.s." + r) for i, r in enumerate(refs)
        ],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest():
    mt = _manifest_types()
    nodes = {}
    for name, refs in [
        ("x", ["y", "z"]),
        ("y", ["x"]),
        ("z", []),
        ("w", ["x"]),
        ("v", ["v"]),
    ]:
        nodes["entity.s." + name] = _node(name, refs)
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def _as_id(item):
    return item if isinstance(item, str) else field(item, "unique_id")


def test_ac_graph_003_cycle_members_placed_consecutively_in_id_order():
    manifest = _build_manifest()

    order = dependency_graph.deploy_order(manifest)
    dependency_graph.cyclic_foreign_keys(manifest)

    assert [_as_id(i) for i in order] == [
        "entity.s.v",
        "entity.s.z",
        "entity.s.x",
        "entity.s.y",
        "entity.s.w",
    ]