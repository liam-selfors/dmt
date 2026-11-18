# hotdocs-criterion: sha256:17a7dafbad729d39e8437040e82643dd8c7f7d438696261781b7aab20b0fe4a9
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


def _node(unique_id, resource_type, name, schema, columns, primary_key,
          unique_keys=None, foreign_keys=None, subject_area=None,
          source_name=None, path="models/model.yml"):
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
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def _build_manifest(mt):
    regions_id = "source.shop.erp.regions"
    customer_id = "entity.shop.customer"
    orders_id = "entity.shop.orders"
    nodes = {
        regions_id: _node(
            regions_id, "source", "regions", "erp",
            [_column("region_id")],
            _key("pk_regions", ["region_id"]),
            source_name="erp",
            path="models/sources.yml",
        ),
        customer_id: _node(
            customer_id, "entity", "customer", "core",
            [_column("id"), _column("email", "text"), _column("region_id")],
            _key("pk_customer", ["id"]),
            unique_keys=[_key("uq_customer_email", ["email"])],
            foreign_keys=[_fk("fk_customer_region", ["region_id"], regions_id, ["region_id"])],
            subject_area="crm",
            path="models/customer.yml",
        ),
        orders_id: _node(
            orders_id, "entity", "orders", "core",
            [_column("id"), _column("customer_id")],
            _key("pk_orders", ["id"]),
            foreign_keys=[_fk("fk_orders_customer", ["customer_id"], customer_id, ["id"])],
            subject_area="sales",
            path="models/orders.yml",
        ),
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def _node_by_name(nodes, name):
    matches = [n for n in nodes if field(n, "name") == name]
    assert len(matches) == 1, name
    return matches[0]


def _column_by_name(node, name):
    matches = [c for c in field(node, "columns") if field(c, "name") == name]
    assert len(matches) == 1, name
    return matches[0]


def test_ac_erdg_001_build_graph_nodes_edges_flags_and_facets():
    mt = _load_manifest_types()
    manifest = _build_manifest(mt)

    graph = erd_graph.build_graph(manifest)

    nodes = list(field(graph, "nodes"))
    edges = list(field(graph, "edges"))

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

    orders = _node_by_name(nodes, "orders")
    customer = _node_by_name(nodes, "customer")

    assert field(_column_by_name(orders, "customer_id"), "fk") is True
    assert field(_column_by_name(customer, "email"), "unique") is True
    assert field(_column_by_name(customer, "id"), "pk") is True

    assert list(field(graph, "subject_areas")) == ["crm", "sales"]
    assert list(field(graph, "schemas")) == ["core", "erp"]