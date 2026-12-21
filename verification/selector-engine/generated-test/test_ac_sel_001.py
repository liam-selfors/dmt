# hotdocs-criterion: sha256:fae15b575165f64938db9257c1f4cac5ff7ac8df6b4fef3ae8eb6360a9edf2af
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


def _fk(name, ref_unique_id, column):
    return {
        "name": name,
        "columns": [column],
        "ref_unique_id": ref_unique_id,
        "referenced_columns": [column],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(unique_id, resource_type, name, *, source_name=None, tags=None,
          foreign_keys=None, path="models/shop.yml"):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": source_name,
        "description": "",
        "subject_area": None,
        "tags": list(tags or []),
        "owner": None,
        "meta": {},
        "columns": [],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": list(foreign_keys or []),
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def _build_manifest():
    mt = _load_manifest_types()
    nodes = {
        "entity.shop.customer": _node(
            "entity.shop.customer", "entity", "customer", tags=["finance"],
        ),
        "entity.shop.orders": _node(
            "entity.shop.orders", "entity", "orders", tags=["finance"],
            foreign_keys=[_fk("fk_orders_customer", "entity.shop.customer", "customer_id")],
        ),
        "entity.shop.order_line": _node(
            "entity.shop.order_line", "entity", "order_line",
            foreign_keys=[_fk("fk_order_line_orders", "entity.shop.orders", "order_id")],
        ),
        "source.shop.erp.regions": _node(
            "source.shop.erp.regions", "source", "regions", source_name="erp",
            path="models/sources.yml",
        ),
    }
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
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


def test_ac_sel_001_select_none_union_and_intersection():
    manifest = _build_manifest()

    all_ids = sorted([
        "entity.shop.customer",
        "entity.shop.orders",
        "entity.shop.order_line",
        "source.shop.erp.regions",
    ])

    result_none = selector_engine.select(manifest, None)
    assert list(result_none) == all_ids

    result_union = selector_engine.select(manifest, ["customer orders"])
    assert list(result_union) == ["entity.shop.customer", "entity.shop.orders"]

    result_intersection = selector_engine.select(manifest, ["orders,tag:finance"])
    assert list(result_intersection) == ["entity.shop.orders"]