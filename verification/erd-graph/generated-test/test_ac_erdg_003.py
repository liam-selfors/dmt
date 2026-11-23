# hotdocs-criterion: sha256:67b41e32e7ac6d8eac94765a5583b38d16064b5a4a98b9144cd31517a4b5e348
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
    return load_module(str(path), "manifest_types")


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


def _manifest():
    mt = _load_manifest_types()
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
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
    )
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
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return mt.manifest_from_dict(d)


def _find_node(graph, unique_id):
    for n in field(graph, "nodes"):
        if field(n, "id") == unique_id:
            return n
    raise AssertionError("node not found: " + unique_id)


def test_ac_erdg_003_dbt_links_applied_per_relation_key():
    manifest = _manifest()
    dbt_links = {
        "core.customer": {
            "sources": ["source.a.core.customer"],
            "models": ["model.a.stg"],
        }
    }
    graph = erd_graph.build_graph(manifest, dbt_links=dbt_links)

    customer = _find_node(graph, "entity.shop.customer")
    orders = _find_node(graph, "entity.shop.orders")

    assert field(customer, "relation_key") == "core.customer"
    assert field(orders, "relation_key") == "core.orders"

    cdbt = field(customer, "dbt")
    assert list(field(cdbt, "sources")) == ["source.a.core.customer"]
    assert list(field(cdbt, "models")) == ["model.a.stg"]
    if isinstance(cdbt, dict):
        assert cdbt == {
            "sources": ["source.a.core.customer"],
            "models": ["model.a.stg"],
        }

    odbt = field(orders, "dbt")
    assert list(field(odbt, "sources")) == []
    assert list(field(odbt, "models")) == []
    if isinstance(odbt, dict):
        assert odbt == {"sources": [], "models": []}