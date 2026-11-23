# hotdocs-criterion: sha256:8a9c75e934739f5996643b45cf7b847b40edea2142658f221af51944084941ce
import importlib.util
import sys
from pathlib import Path

import pytest

import dependency_graph


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(
        p for p in Path(dependency_graph.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _column(name, type_="bigint", nullable=False):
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


def _fk(name, columns, ref_unique_id, referenced_columns):
    return {
        "name": name,
        "columns": list(columns),
        "ref_unique_id": ref_unique_id,
        "referenced_columns": list(referenced_columns),
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, columns, pk_columns, foreign_keys):
    return {
        "unique_id": "entity.s." + name,
        "resource_type": "entity",
        "package": "s",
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
        "primary_key": {
            "name": "pk_" + name,
            "columns": list(pk_columns),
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


def _build_manifest():
    mt = _load_manifest_types()
    customer = _node(
        "customer",
        [_column("customer_id")],
        ["customer_id"],
        [],
    )
    product = _node(
        "product",
        [_column("product_id")],
        ["product_id"],
        [],
    )
    orders = _node(
        "orders",
        [
            _column("order_id"),
            _column("customer_id"),
            _column("billing_customer_id"),
            _column("product_id"),
        ],
        ["order_id"],
        [
            _fk(
                "fk_orders_customer",
                ["customer_id"],
                "entity.s.customer",
                ["customer_id"],
            ),
            _fk(
                "fk_orders_billing_customer",
                ["billing_customer_id"],
                "entity.s.customer",
                ["customer_id"],
            ),
            _fk(
                "fk_orders_product",
                ["product_id"],
                "entity.s.product",
                ["product_id"],
            ),
        ],
    )
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.s.orders": orders,
            "entity.s.customer": customer,
            "entity.s.product": product,
        },
    }
    return mt.manifest_from_dict(d)


def test_ac_graph_001_parents_and_children():
    m = _build_manifest()

    assert list(dependency_graph.parents(m, "entity.s.orders")) == [
        "entity.s.customer",
        "entity.s.product",
    ]
    assert list(dependency_graph.children(m, "entity.s.customer")) == [
        "entity.s.orders"
    ]
    assert list(dependency_graph.parents(m, "entity.s.customer")) == []

    with pytest.raises(dependency_graph.GraphError) as excinfo:
        dependency_graph.parents(m, "entity.s.nope")
    assert "entity.s.nope" in str(excinfo.value)