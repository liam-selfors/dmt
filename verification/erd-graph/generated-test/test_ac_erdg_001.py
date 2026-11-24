# hotdocs-criterion: sha256:5071140d1100e6c88b141061ee496c608b2cfc3883eec89413a8da35853c68fd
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
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, "manifest_types")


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


def _fk(name, columns, ref, ref_cols):
    return {
        "name": name,
        "columns": list(columns),
        "ref_unique_id": ref,
        "referenced_columns": list(ref_cols),
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(unique_id, resource_type, name, schema, source_name, subject_area,
          columns, primary_key, unique_keys, foreign_keys, path):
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
        "unique_keys": unique_keys,
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def _build_manifest(mt):
    regions = _node(
        "source.shop.erp.regions", "source", "regions", "erp", "erp", None,
        [_column("region_id"), _column("name", "text", True)],
        _key("pk_regions", ["region_id"]), [], [],
        "models/sources.yml",
    )
    customer = _node(
        "entity.shop.customer", "entity", "customer", "core", None, "crm",
        [_column("id"), _column("email", "text", True), _column("region_id", "bigint", True)],
        _key("pk_customer", ["id"]),
        [_key("uq_customer_email", ["email"])],
        [_fk("fk_customer_region", ["region_id"], "source.shop.erp.regions", ["region_id"])],
        "models/customer.yml",
    )
    orders = _node(
        "entity.shop.orders", "entity", "orders", "core", None, "sales",
        [_column("id"), _column("customer_id")],
        _key("pk_orders", ["id"]),
        [],
        [_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
        "models/orders.yml",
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


def _node_by_id(nodes, node_id):
    for n in nodes:
        if field(n, "id") == node_id:
            return n
    raise AssertionError("node not found: " + repr(node_id))


def _column_by_name(node, name):
    for c in field(node, "columns"):
        if field(c, "name") == name:
            return c
    raise AssertionError("column not found: " + repr(name))


def test_ac_erdg_001_build_graph_nodes_edges_and_flags():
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

    orders = _node_by_id(nodes, "entity.shop.orders")
    customer = _node_by_id(nodes, "entity.shop.customer")

    assert field(_column_by_name(orders, "customer_id"), "fk") is True
    assert field(_column_by_name(customer, "email"), "unique") is True
    assert field(_column_by_name(customer, "id"), "pk") is True

    assert list(field(graph, "subject_areas")) == ["crm", "sales"]
    assert list(field(graph, "schemas")) == ["core", "erp"]