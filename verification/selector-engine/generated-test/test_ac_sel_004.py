# hotdocs-criterion: sha256:efabc01abc4f5df28e59061bc716a2e4810b54d5395ecfb81a34e0f437f20777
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
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _fk(name, ref_uid):
    return {
        "name": name,
        "columns": ["ref_id"],
        "ref_unique_id": ref_uid,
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


def _manifest():
    mt = _load_manifest_types()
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
    return mt.manifest_from_dict(d)


def test_ac_sel_004_exclude_with_graph_operators():
    manifest = _manifest()

    first = selector_engine.select(manifest, ["orders+"], ["payment"])
    assert list(first) == ["entity.shop.line", "entity.shop.orders"]

    second = selector_engine.select(manifest, None, ["+orders"])
    assert list(second) == ["entity.shop.line", "entity.shop.payment"]