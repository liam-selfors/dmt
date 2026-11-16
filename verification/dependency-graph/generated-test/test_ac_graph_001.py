import importlib.util
import os
import sys
import types

import pytest

import dependency_graph


def _tool_root():
    path = os.path.dirname(os.path.abspath(dependency_graph.__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def _load_manifest_types():
    root = _tool_root()
    if root is None:
        return None
    base = os.path.join(root, "gen", "manifest-types")
    for candidate in (
        os.path.join(base, "manifest_types.py"),
        os.path.join(base, "manifest_types", "__init__.py"),
    ):
        if os.path.isfile(candidate):
            name = "manifest_types_for_ac_graph_001"
            spec = importlib.util.spec_from_file_location(name, candidate)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            return module
    return None


def _fk(name, column, ref):
    return {
        "name": name,
        "columns": [column],
        "ref_unique_id": ref,
        "referenced_columns": [column],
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


def _node(name, columns, fks):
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
        "columns": [_column(c) for c in columns],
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


def _manifest_dict():
    nodes = {
        "entity.s.customer": _node("customer", ["customer_id"], []),
        "entity.s.product": _node("product", ["product_id"], []),
        "entity.s.orders": _node(
            "orders",
            ["order_id", "customer_id", "billing_customer_id", "product_id"],
            [
                _fk("fk_orders_customer", "customer_id", "entity.s.customer"),
                _fk("fk_orders_billing_customer", "billing_customer_id",
                    "entity.s.customer"),
                _fk("fk_orders_product", "product_id", "entity.s.product"),
            ],
        ),
    }
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def _to_ns(value):
    if isinstance(value, dict):
        return types.SimpleNamespace(**{k: _to_ns(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_to_ns(v) for v in value]
    return value


def _build_manifest():
    d = _manifest_dict()
    mt = _load_manifest_types()
    if mt is not None:
        return mt.manifest_from_dict(d)
    ns = _to_ns({k: v for k, v in d.items() if k != "nodes"})
    ns.nodes = {k: _to_ns(v) for k, v in d["nodes"].items()}
    return ns


def test_parents_and_children():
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
    assert isinstance(excinfo.value, ValueError)