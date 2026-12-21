# hotdocs-criterion: sha256:5c4083f4b7fced5857bc811f6f7749634f602b5f9ffd4a5178c55809ccabce90
"""AC-GRAPH-003: a foreign key cycle is deployed consecutively, in unique id
order, once every outside entity its members reference has been placed."""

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
    gen = next(
        p for p in Path(dependency_graph.__file__).resolve().parents if p.name == "gen"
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


def _fk(name, ref):
    return {
        "name": name,
        "columns": ["id"],
        "ref_unique_id": ref,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, refs):
    uid = "entity.s." + name
    return {
        "unique_id": uid,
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
            {
                "name": "id",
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
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [
            _fk("fk_" + name + "_" + r.split(".")[-1], r) for r in refs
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
        ("x", ["entity.s.y", "entity.s.z"]),
        ("y", ["entity.s.x"]),
        ("z", []),
        ("w", ["entity.s.x"]),
        ("v", ["entity.s.v"]),
    ]:
        n = _node(name, refs)
        nodes[n["unique_id"]] = n
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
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


def _ids(items):
    out = []
    for item in items:
        out.append(item if isinstance(item, str) else field(item, "unique_id"))
    return out


def test_ac_graph_003_cycle_placed_consecutively_in_unique_id_order():
    manifest = _build_manifest()

    order = dependency_graph.deploy_order(manifest)
    cycles = dependency_graph.cyclic_foreign_keys(manifest)

    assert isinstance(cycles, list)
    assert _ids(list(order)) == [
        "entity.s.v",
        "entity.s.z",
        "entity.s.x",
        "entity.s.y",
        "entity.s.w",
    ]