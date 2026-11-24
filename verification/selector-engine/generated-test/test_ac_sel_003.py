# hotdocs-criterion: sha256:98726427e5b3e9e0e3f5e4aa0ca917459a6928f0d99c5bb422348649bc402d49
import importlib.util
import os
import sys
from pathlib import Path

import selector_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(selector_engine.__file__).resolve().parents if p.name == "gen")


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _fk(name, ref):
    return {
        "name": name,
        "columns": [ref.split(".")[-1] + "_id"],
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
        "foreign_keys": fks,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _manifest_types()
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


C = "entity.shop.customer"
O = "entity.shop.orders"
L = "entity.shop.line"
P = "entity.shop.payment"


def test_ac_sel_003_graph_operators():
    m = _manifest()

    assert selector_engine.select(m, ["+orders"]) == sorted([C, O])
    assert selector_engine.select(m, ["orders+"]) == sorted([L, O, P])
    assert selector_engine.select(m, ["1+line"]) == sorted([L, O])
    assert selector_engine.select(m, ["customer+1"]) == sorted([C, O])
    assert selector_engine.select(m, ["@customer"]) == sorted([C, L, O, P])