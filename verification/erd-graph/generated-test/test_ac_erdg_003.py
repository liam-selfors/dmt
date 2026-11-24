# hotdocs-criterion: sha256:5152bb87ea33cc37380f2d8fda7a703ba7f579e20ca49972f45b36d054d1fe12
import importlib.util
import os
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


def _manifest_types():
    gen = next(p for p in Path(erd_graph.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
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
        "subject_area": "sales",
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


def _build_manifest(mt):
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
        "metadata": mt.new_metadata(),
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


def _find_node(nodes, relation_key):
    for n in nodes:
        if field(n, "relation_key") == relation_key:
            return n
    raise AssertionError("no node with relation_key " + repr(relation_key))


def _as_plain(dbt):
    return {
        "sources": list(field(dbt, "sources")),
        "models": list(field(dbt, "models")),
    }


def test_ac_erdg_003_dbt_taken_from_dbt_links():
    mt = _manifest_types()
    manifest = _build_manifest(mt)
    dbt_links = {
        "core.customer": {
            "sources": ["source.a.core.customer"],
            "models": ["model.a.stg"],
        }
    }

    graph = erd_graph.build_graph(manifest, dbt_links=dbt_links)

    nodes = list(field(graph, "nodes"))
    customer = _find_node(nodes, "core.customer")
    orders = _find_node(nodes, "core.orders")

    assert _as_plain(field(customer, "dbt")) == {
        "sources": ["source.a.core.customer"],
        "models": ["model.a.stg"],
    }
    assert _as_plain(field(orders, "dbt")) == {"sources": [], "models": []}