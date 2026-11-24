# hotdocs-criterion: sha256:36b076aabe393834e780aa6ec65443cbe05ba6d1ea5f80a5e9d93e8dad3f2149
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
    gen = next(p for p in Path(selector_engine.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _node(name, refs):
    fks = []
    for ref in refs:
        fks.append({
            "name": "fk_" + name + "_" + ref,
            "columns": [ref + "_id"],
            "ref_unique_id": "entity.shop." + ref,
            "referenced_columns": [ref + "_id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        })
    return {
        "unique_id": "entity.shop." + name,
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
        "columns": [],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": fks,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _chain_manifest():
    mt = _load_manifest_types()
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            # chain: line -> payment -> orders
            "entity.shop.orders": _node("orders", []),
            "entity.shop.payment": _node("payment", ["orders"]),
            "entity.shop.line": _node("line", ["payment"]),
        },
    }
    return mt.manifest_from_dict(d)


def test_ac_sel_004_exclude_removes_matched_nodes_with_graph_operators():
    manifest = _chain_manifest()

    first = selector_engine.select(manifest, ["orders+"], ["payment"])
    second = selector_engine.select(manifest, None, ["+orders"])

    assert list(first) == ["entity.shop.line", "entity.shop.orders"]
    assert list(second) == ["entity.shop.line", "entity.shop.payment"]