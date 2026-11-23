# hotdocs-criterion: sha256:340cedd87814909489ee1f35c338a0d07f3cadaac06a750025c62a67ca103352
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


def _node(unique_id, name, columns, primary_key, foreign_keys):
    return {
        "unique_id": unique_id,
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


def _manifest(mt):
    customer = _node(
        "entity.shop.customer",
        "customer",
        [_column("id", "bigint", False), _column("name", "string", True)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "entity.shop.orders",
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


def test_ac_erdg_002_plan_changes_and_enforcement_modes():
    mt = _load_manifest_types()
    manifest = _manifest(mt)
    plan = {
        "steps": [
            {"kind": "create_table", "unique_id": "entity.shop.orders",
             "relation_key": "core.orders"},
            {"kind": "add_column", "unique_id": "entity.shop.customer",
             "relation_key": "core.customer"},
            {"kind": "drop_table", "unique_id": "entity.shop.old",
             "relation_key": "core.old"},
        ],
        "enforcement": {"entity.shop.orders": {"fk_orders_customer": "test"}},
    }

    graph = erd_graph.build_graph(manifest, plan=plan)

    nodes = {field(n, "id"): n for n in field(graph, "nodes")}

    assert "entity.shop.orders" in nodes
    assert field(nodes["entity.shop.orders"], "change") == "added"

    assert "entity.shop.customer" in nodes
    assert field(nodes["entity.shop.customer"], "change") == "changed"

    assert "dropped:core.old" in nodes
    dropped = nodes["dropped:core.old"]
    assert field(dropped, "name") == "old"
    assert field(dropped, "change") == "dropped"
    assert field(dropped, "schema") == "core"
    assert field(dropped, "resource_type") == "entity"
    assert field(dropped, "relation_key") == "core.old"
    assert list(field(dropped, "columns")) == []

    edges = [e for e in field(graph, "edges")
             if field(e, "source") == "entity.shop.orders"
             and field(e, "name") == "fk_orders_customer"]
    assert len(edges) == 1
    assert field(edges[0], "mode") == "test"