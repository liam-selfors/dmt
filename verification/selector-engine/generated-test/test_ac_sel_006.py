# hotdocs-criterion: sha256:13f6852ad62212546e1a538b8c4e1983d33cf77970f721eea250cee03caa97d7
"""AC-SEL-006: state:modified includes new and modified nodes; state:new only new nodes."""

import copy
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
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=True):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, columns, foreign_keys=None):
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
        "columns": columns,
        "primary_key": {"name": "pk_" + name, "columns": [columns[0]["name"]], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict(nodes):
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def _orders_fk():
    return {
        "name": "fk_orders_customer",
        "columns": ["customer_id"],
        "ref_unique_id": "entity.shop.customer",
        "referenced_columns": ["customer_id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def test_ac_sel_006_state_modified_and_new():
    mt = _load_manifest_types()

    customer = _node("customer", [_column("customer_id", "bigint", False), _column("name", "string")])
    orders_prev = _node(
        "orders",
        [_column("order_id", "bigint", False), _column("customer_id", "bigint", False)],
        [_orders_fk()],
    )
    orders_cur = _node(
        "orders",
        [
            _column("order_id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("amount", "decimal(18,2)"),
        ],
        [_orders_fk()],
    )
    refund = _node("refund", [_column("refund_id", "bigint", False), _column("order_id", "bigint")])

    previous = mt.manifest_from_dict(_manifest_dict([copy.deepcopy(customer), orders_prev]))
    current = mt.manifest_from_dict(_manifest_dict([copy.deepcopy(customer), orders_cur, refund]))

    modified = selector_engine.select(current, ["state:modified"], previous=previous)
    new = selector_engine.select(current, ["state:new"], previous=previous)

    assert list(modified) == ["entity.shop.orders", "entity.shop.refund"]
    assert list(new) == ["entity.shop.refund"]