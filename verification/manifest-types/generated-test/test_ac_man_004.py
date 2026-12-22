# hotdocs-criterion: sha256:3b5bc87b15e933aab4c46113193ed663e84be7bc22be1ac1a5a1e27be22fd3cc
"""AC-MAN-004: node_checksum ignores original_file_path, reflects any other change,
and always has the form "sha256:<64 lowercase hex digits>"."""

import copy
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_, nullable, description):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node_dict():
    return {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "Customer orders",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("order_id", "bigint", False, "The order id"),
            _column("customer_id", "bigint", False, "The customer"),
            _column("amount", "decimal(18,2)", True, "Order amount"),
        ],
        "primary_key": {
            "name": "pk_orders",
            "columns": ["order_id"],
            "enforcement": "auto",
        },
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [
            {"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}
        ],
        "indexes": [
            {"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False}
        ],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }


def _manifest_dict(node):
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": manifest_types.dmt_version(),
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {node["unique_id"]: node},
    }


def _build_node(node_dict):
    manifest = manifest_types.manifest_from_dict(_manifest_dict(copy.deepcopy(node_dict)))
    nodes = field(manifest, "nodes")
    return nodes[node_dict["unique_id"]]


def test_ac_man_004_node_checksum():
    a_dict = _node_dict()

    b_dict = copy.deepcopy(a_dict)
    b_dict["original_file_path"] = "models/elsewhere/orders_moved.yml"

    c_dict = copy.deepcopy(a_dict)
    c_dict["columns"][1]["description"] = "The customer who placed the order"

    node_a = _build_node(a_dict)
    node_b = _build_node(b_dict)
    node_c = _build_node(c_dict)

    checksum_a = manifest_types.node_checksum(node_a)
    checksum_b = manifest_types.node_checksum(node_b)
    checksum_c = manifest_types.node_checksum(node_c)

    for checksum in (checksum_a, checksum_b, checksum_c):
        assert isinstance(checksum, str)
        assert CHECKSUM_RE.match(checksum), checksum

    assert checksum_a == checksum_b
    assert checksum_c != checksum_a