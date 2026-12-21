# hotdocs-criterion: sha256:d0138b9b8a0571c92a8c349e2d921fa159eb4afdd90d508b7bde2e957d5dfb6b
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
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _node(unique_id, name, columns, primary_key, foreign_keys):
    return {
        "unique_id": unique_id,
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


def _column(name, nullable):
    return {
        "name": name,
        "type": "bigint",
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


def _build_manifest(mt):
    customer = _node(
        "entity.a.customer",
        "customer",
        [_column("id", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "entity.a.orders",
        "orders",
        [_column("id", False), _column("customer_id", False)],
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
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "a",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.a.customer": customer,
            "entity.a.orders": orders,
        },
    }
    return mt.manifest_from_dict(d)


def test_ac_erdg_003_dbt_links_applied_by_relation_key():
    mt = _load_manifest_types()
    manifest = _build_manifest(mt)

    customer_links = {"sources": ["source.a.core.customer"], "models": ["model.a.stg"]}
    dbt_links = {"core.customer": customer_links}

    graph = erd_graph.build_graph(manifest, dbt_links=dbt_links)

    nodes = field(graph, "nodes")
    by_id = {field(n, "id"): n for n in nodes}
    assert "entity.a.customer" in by_id
    assert "entity.a.orders" in by_id

    customer = by_id["entity.a.customer"]
    orders = by_id["entity.a.orders"]

    assert field(customer, "relation_key") == "core.customer"
    assert field(orders, "relation_key") == "core.orders"

    customer_dbt = field(customer, "dbt")
    assert list(field(customer_dbt, "sources")) == ["source.a.core.customer"]
    assert list(field(customer_dbt, "models")) == ["model.a.stg"]

    orders_dbt = field(orders, "dbt")
    assert list(field(orders_dbt, "sources")) == []
    assert list(field(orders_dbt, "models")) == []