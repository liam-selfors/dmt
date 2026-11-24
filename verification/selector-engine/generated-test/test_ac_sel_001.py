# hotdocs-criterion: sha256:ccf53f7bb6e8571e0325f19494e82aa0b8012221906221da856b5f76abe52c67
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
    gen = next(
        p for p in Path(selector_engine.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _fk(name, column, ref_uid, ref_column):
    return {
        "name": name,
        "columns": [column],
        "ref_unique_id": ref_uid,
        "referenced_columns": [ref_column],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _column(name):
    return {
        "name": name,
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


def _node(unique_id, resource_type, name, *, source_name=None, tags=None,
          foreign_keys=None, columns=None, path=None):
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
        "columns": list(columns or []),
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
            "entity.shop.customer", "entity", "customer",
            tags=["finance"],
            columns=[_column("customer_id")],
            path="models/customer.yml",
        ),
        "entity.shop.orders": _node(
            "entity.shop.orders", "entity", "orders",
            tags=["finance"],
            columns=[_column("order_id"), _column("customer_id")],
            foreign_keys=[_fk("fk_orders_customer", "customer_id",
                              "entity.shop.customer", "customer_id")],
            path="models/orders.yml",
        ),
        "entity.shop.order_line": _node(
            "entity.shop.order_line", "entity", "order_line",
            columns=[_column("order_line_id"), _column("order_id")],
            foreign_keys=[_fk("fk_order_line_orders", "order_id",
                              "entity.shop.orders", "order_id")],
            path="models/order_line.yml",
        ),
        "source.shop.erp.regions": _node(
            "source.shop.erp.regions", "source", "regions",
            source_name="erp",
            columns=[_column("region_id")],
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


ALL_IDS = sorted([
    "entity.shop.customer",
    "entity.shop.orders",
    "entity.shop.order_line",
    "source.shop.erp.regions",
])


def test_select_none_returns_all_nodes_sorted():
    manifest = _build_manifest()
    result = selector_engine.select(manifest, None)
    assert list(result) == ALL_IDS


def test_select_space_separated_terms_is_union():
    manifest = _build_manifest()
    result = selector_engine.select(manifest, ["customer orders"])
    assert list(result) == ["entity.shop.customer", "entity.shop.orders"]


def test_select_comma_separated_atoms_is_intersection():
    manifest = _build_manifest()
    result = selector_engine.select(manifest, ["orders,tag:finance"])
    assert list(result) == ["entity.shop.orders"]