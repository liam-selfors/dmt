# hotdocs-criterion: sha256:b623cdcb6b781975a182068fe63ed5a1c1e07438b75414beb928661ddfb18795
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
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _node(unique_id, resource_type, name, *, source_name=None, tags=None, fks=None, path=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core" if resource_type == "entity" else "erp",
        "source_name": source_name,
        "description": "",
        "subject_area": None,
        "tags": list(tags or []),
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
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": list(fks or []),
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path or ("models/" + name + ".yml"),
    }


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


def _manifest():
    mt = _load_manifest_types()
    nodes = {
        "entity.shop.customer": _node(
            "entity.shop.customer", "entity", "customer", tags=["finance"]
        ),
        "entity.shop.orders": _node(
            "entity.shop.orders",
            "entity",
            "orders",
            tags=["finance"],
            fks=[_fk("fk_orders_customer", "entity.shop.customer")],
        ),
        "entity.shop.order_line": _node(
            "entity.shop.order_line",
            "entity",
            "order_line",
            fks=[_fk("fk_order_line_orders", "entity.shop.orders")],
        ),
        "source.shop.erp.regions": _node(
            "source.shop.erp.regions",
            "source",
            "regions",
            source_name="erp",
            path="models/sources.yml",
        ),
    }
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def test_ac_sel_001_union_and_intersection():
    m = _manifest()

    all_ids = sorted(
        [
            "entity.shop.customer",
            "entity.shop.orders",
            "entity.shop.order_line",
            "source.shop.erp.regions",
        ]
    )

    assert list(selector_engine.select(m, None)) == all_ids
    assert list(selector_engine.select(m, ["customer orders"])) == [
        "entity.shop.customer",
        "entity.shop.orders",
    ]
    assert list(selector_engine.select(m, ["orders,tag:finance"])) == [
        "entity.shop.orders"
    ]