# hotdocs-criterion: sha256:af3dac284b4b1f3bddae7bb35ff37ea2722a12a216eea684d7c4d9b2fc897bda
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
    return load_module(path, "manifest_types")


def _fk(name, target):
    return {
        "name": name,
        "columns": [target.split(".")[-1] + "_id"],
        "ref_unique_id": target,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, fks):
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
    # customer <- orders <- line ; orders <- payment
    nodes = {
        "entity.shop.customer": _node("customer", []),
        "entity.shop.orders": _node("orders", [_fk("fk_orders_customer", "entity.shop.customer")]),
        "entity.shop.line": _node("line", [_fk("fk_line_orders", "entity.shop.orders")]),
        "entity.shop.payment": _node("payment", [_fk("fk_payment_orders", "entity.shop.orders")]),
    }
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
        "nodes": nodes,
    }
    return _load_manifest_types().manifest_from_dict(d)


def test_exclude_with_children_operator_select():
    manifest = _chain_manifest()
    result = selector_engine.select(manifest, ["orders+"], ["payment"])
    assert list(result) == ["entity.shop.line", "entity.shop.orders"]


def test_exclude_with_parents_operator():
    manifest = _chain_manifest()
    result = selector_engine.select(manifest, None, ["+orders"])
    assert list(result) == ["entity.shop.line", "entity.shop.payment"]