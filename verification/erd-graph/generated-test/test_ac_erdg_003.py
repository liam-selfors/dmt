# hotdocs-criterion: sha256:063f0086b90aa3488d2ac5b901611b7261e74793414964bd8b8aa5cb3b5684bd
import importlib.util
import sys
from pathlib import Path

import erd_graph


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(p for p in Path(erd_graph.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(path, "manifest_types")


def _column(name, type_, nullable):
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


def _node(name, columns, primary_key, foreign_keys):
    return {
        "unique_id": "entity.a." + name,
        "resource_type": "entity",
        "package": "a",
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
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    customer = _node(
        "customer",
        [_column("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "orders",
        [_column("id", "bigint", False), _column("customer_id", "bigint", False)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.a.customer",
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
    )
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "a",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.a.customer": customer,
            "entity.a.orders": orders,
        },
    }


def test_ac_erdg_003_dbt_links_populate_node_dbt():
    manifest_types = _load_manifest_types()
    manifest = manifest_types.manifest_from_dict(_manifest_dict())

    links = {
        "core.customer": {
            "sources": ["source.a.core.customer"],
            "models": ["model.a.stg"],
        }
    }

    graph = erd_graph.build_graph(manifest, dbt_links=links)

    nodes = field(graph, "nodes")
    by_id = {field(n, "id"): n for n in nodes}
    assert "entity.a.customer" in by_id
    assert "entity.a.orders" in by_id

    customer_dbt = field(by_id["entity.a.customer"], "dbt")
    assert field(customer_dbt, "sources") == ["source.a.core.customer"]
    assert field(customer_dbt, "models") == ["model.a.stg"]
    if isinstance(customer_dbt, dict):
        assert customer_dbt == {
            "sources": ["source.a.core.customer"],
            "models": ["model.a.stg"],
        }

    orders_dbt = field(by_id["entity.a.orders"], "dbt")
    assert field(orders_dbt, "sources") == []
    assert field(orders_dbt, "models") == []
    if isinstance(orders_dbt, dict):
        assert orders_dbt == {"sources": [], "models": []}