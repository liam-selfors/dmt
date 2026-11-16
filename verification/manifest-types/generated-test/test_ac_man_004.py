import copy
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
UID = "entity.shop.orders"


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
        "unique_id": UID,
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "Customer orders",
        "subject_area": None,
        "tags": ["core"],
        "owner": None,
        "meta": {},
        "columns": [
            _column("order_id", "bigint", False, "Order identifier"),
            _column("customer_id", "bigint", False, "Customer identifier"),
            _column("amount", "decimal(12,2)", True, "Order amount"),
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
        "grants": [{"privilege": "select", "to": ["analyst"]}],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }


def _manifest_dict(node):
    return {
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
        "nodes": {UID: node},
    }


def _build_node(node_dict):
    m = manifest_types.manifest_from_dict(_manifest_dict(copy.deepcopy(node_dict)))
    nodes = field(m, "nodes")
    return nodes[UID]


def test_node_checksum_ignores_original_file_path_only():
    a_dict = _node_dict()

    b_dict = copy.deepcopy(a_dict)
    b_dict["original_file_path"] = "models/elsewhere/orders_moved.yml"

    c_dict = copy.deepcopy(a_dict)
    c_dict["columns"][1]["description"] = "Customer identifier (changed)"

    node_a = _build_node(a_dict)
    node_b = _build_node(b_dict)
    node_c = _build_node(c_dict)

    sum_a = manifest_types.node_checksum(node_a)
    sum_b = manifest_types.node_checksum(node_b)
    sum_c = manifest_types.node_checksum(node_c)

    for s in (sum_a, sum_b, sum_c):
        assert isinstance(s, str)
        assert CHECKSUM_RE.match(s), s

    assert sum_a == sum_b
    assert sum_c != sum_a
    assert sum_c != sum_b

    # Deterministic: repeated calls give the same result.
    assert manifest_types.node_checksum(node_a) == sum_a