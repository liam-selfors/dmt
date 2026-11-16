import importlib.util
import sys
from pathlib import Path

import pytest

import dependency_graph


def _tool_root():
    here = Path(dependency_graph.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            return parent.parent
    raise RuntimeError("could not locate gen/ above module under test")


def _load_manifest_types():
    slug = "manifest-types"
    module_name = "manifest_types"
    base = _tool_root() / "gen" / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    path = flat if flat.exists() else pkg
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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


def _fk(name, columns, ref, ref_columns):
    return {
        "name": name,
        "columns": columns,
        "ref_unique_id": ref,
        "referenced_columns": ref_columns,
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, columns, pk_cols, foreign_keys):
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
            "columns": pk_cols,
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


@pytest.fixture
def manifest():
    mt = _load_manifest_types()
    customer = _node(
        "customer", [_column("customer_id")], ["customer_id"], []
    )
    product = _node(
        "product", [_column("product_id")], ["product_id"], []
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
        "metadata": mt.new_metadata(),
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


def test_parents_and_children(manifest):
    assert list(dependency_graph.parents(manifest, "entity.s.orders")) == [
        "entity.s.customer",
        "entity.s.product",
    ]
    assert list(dependency_graph.children(manifest, "entity.s.customer")) == [
        "entity.s.orders",
    ]
    assert list(dependency_graph.parents(manifest, "entity.s.customer")) == []


def test_parents_unknown_node_raises(manifest):
    with pytest.raises(dependency_graph.GraphError) as excinfo:
        dependency_graph.parents(manifest, "entity.s.nope")
    assert "entity.s.nope" in str(excinfo.value)