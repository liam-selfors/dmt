# hotdocs-criterion: sha256:bd018e6dc423ee926e5ff82328b3608846cc75b69cde98e16d6ca9476aff2acd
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


def _fk(name, column, target, ref_column):
    return {
        "name": name,
        "columns": [column],
        "ref_unique_id": target,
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


def _node(name, columns, foreign_keys):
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
        "columns": [_column(c) for c in columns],
        "primary_key": {
            "name": "pk_" + name,
            "columns": [columns[0]],
            "enforcement": "auto",
        },
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


CUSTOMER = "entity.shop.customer"
ORDERS = "entity.shop.orders"
LINE = "entity.shop.line"
PAYMENT = "entity.shop.payment"


def _manifest():
    manifest_types = _load_manifest_types()
    nodes = {
        CUSTOMER: _node("customer", ["customer_id"], []),
        ORDERS: _node(
            "orders",
            ["order_id", "customer_id"],
            [_fk("fk_orders_customer", "customer_id", CUSTOMER, "customer_id")],
        ),
        LINE: _node(
            "line",
            ["line_id", "order_id"],
            [_fk("fk_line_orders", "order_id", ORDERS, "order_id")],
        ),
        PAYMENT: _node(
            "payment",
            ["payment_id", "order_id"],
            [_fk("fk_payment_orders", "order_id", ORDERS, "order_id")],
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
    return manifest_types.manifest_from_dict(d)


def test_ac_sel_003_graph_operators():
    manifest = _manifest()

    assert selector_engine.select(manifest, ["+orders"]) == sorted([CUSTOMER, ORDERS])
    assert selector_engine.select(manifest, ["orders+"]) == sorted([LINE, ORDERS, PAYMENT])
    assert selector_engine.select(manifest, ["1+line"]) == sorted([LINE, ORDERS])
    assert selector_engine.select(manifest, ["customer+1"]) == sorted([CUSTOMER, ORDERS])
    assert selector_engine.select(manifest, ["@customer"]) == sorted(
        [CUSTOMER, ORDERS, LINE, PAYMENT]
    )