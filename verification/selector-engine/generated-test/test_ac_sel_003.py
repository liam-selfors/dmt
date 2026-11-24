# hotdocs-criterion: sha256:ac591583a7f32cbf333711f6cde9c2e6e858497ce94b1ad9802db614b98d4b80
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


def _fk(name, ref):
    return {
        "name": name,
        "columns": [ref + "_id"],
        "ref_unique_id": "entity.shop." + ref,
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


def _build_manifest():
    mt = _load_manifest_types()
    nodes = {
        "entity.shop.customer": _node("customer", []),
        "entity.shop.orders": _node("orders", [_fk("fk_orders_customer", "customer")]),
        "entity.shop.line": _node("line", [_fk("fk_line_orders", "orders")]),
        "entity.shop.payment": _node("payment", [_fk("fk_payment_orders", "orders")]),
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


CUSTOMER = "entity.shop.customer"
LINE = "entity.shop.line"
ORDERS = "entity.shop.orders"
PAYMENT = "entity.shop.payment"


def test_ac_sel_003_graph_operators():
    manifest = _build_manifest()

    assert selector_engine.select(manifest, ["+orders"]) == [CUSTOMER, ORDERS]
    assert selector_engine.select(manifest, ["orders+"]) == [LINE, ORDERS, PAYMENT]
    assert selector_engine.select(manifest, ["1+line"]) == [LINE, ORDERS]
    assert selector_engine.select(manifest, ["customer+1"]) == [CUSTOMER, ORDERS]
    assert selector_engine.select(manifest, ["@customer"]) == [
        CUSTOMER,
        LINE,
        ORDERS,
        PAYMENT,
    ]