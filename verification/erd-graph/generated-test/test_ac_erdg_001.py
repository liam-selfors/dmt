# hotdocs-criterion: sha256:f9954e6075c58b1a6e1d580b42660d1a1efd9ecfb98a9016ed22456d5e22bae6
"""AC-ERDG-001: build_graph produces nodes, edges, flags and sorted distinct lists."""

import importlib.util
import os
import sys
from pathlib import Path

import erd_graph


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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


def _key(name, columns):
    return {"name": name, "columns": list(columns), "enforcement": "auto"}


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


def _node(unique_id, resource_type, name, schema, *, source_name=None,
          subject_area=None, columns=None, primary_key=None, unique_keys=None,
          foreign_keys=None, original_file_path="models/model.yml"):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": source_name,
        "description": "",
        "subject_area": subject_area,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns or [],
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _build_manifest():
    mt = _manifest_types()
    regions = _node(
        "source.shop.erp.regions", "source", "regions", "erp",
        source_name="erp",
        columns=[_column("region_id", "bigint", nullable=False)],
        primary_key=_key("pk_regions", ["region_id"]),
        original_file_path="models/sources.yml",
    )
    customer = _node(
        "entity.shop.customer", "entity", "customer", "core",
        subject_area="crm",
        columns=[
            _column("id", "bigint", nullable=False),
            _column("email", "varchar"),
            _column("region_id", "bigint"),
        ],
        primary_key=_key("pk_customer", ["id"]),
        unique_keys=[_key("uq_customer_email", ["email"])],
        foreign_keys=[_fk("fk_customer_region", ["region_id"],
                          "source.shop.erp.regions", ["region_id"])],
        original_file_path="models/customer.yml",
    )
    orders = _node(
        "entity.shop.orders", "entity", "orders", "core",
        subject_area="sales",
        columns=[
            _column("id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=False),
        ],
        primary_key=_key("pk_orders", ["id"]),
        foreign_keys=[_fk("fk_orders_customer", ["customer_id"],
                          "entity.shop.customer", ["id"])],
        original_file_path="models/orders.yml",
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            regions["unique_id"]: regions,
            customer["unique_id"]: customer,
            orders["unique_id"]: orders,
        },
    }
    return mt.manifest_from_dict(d)


def _node_by_id(graph, unique_id):
    for n in field(graph, "nodes"):
        if field(n, "id") == unique_id:
            return n
    raise AssertionError("node not found: " + unique_id)


def _column_of(node, name):
    for c in field(node, "columns"):
        if field(c, "name") == name:
            return c
    raise AssertionError("column not found: " + name)


def test_ac_erdg_001_build_graph_nodes_edges_and_flags():
    manifest = _build_manifest()
    graph = erd_graph.build_graph(manifest)

    nodes = field(graph, "nodes")
    edges = field(graph, "edges")
    assert len(nodes) == 3
    assert len(edges) == 2

    node_ids = [field(n, "id") for n in nodes]
    assert node_ids == sorted(node_ids)
    assert set(node_ids) == {
        "entity.shop.customer",
        "entity.shop.orders",
        "source.shop.erp.regions",
    }

    edge_ids = [field(e, "id") for e in edges]
    assert edge_ids == sorted(edge_ids)

    orders = _node_by_id(graph, "entity.shop.orders")
    customer = _node_by_id(graph, "entity.shop.customer")

    assert field(_column_of(orders, "customer_id"), "fk") is True
    assert field(_column_of(customer, "email"), "unique") is True
    assert field(_column_of(customer, "id"), "pk") is True

    assert list(field(graph, "subject_areas")) == ["crm", "sales"]
    assert list(field(graph, "schemas")) == ["core", "erp"]