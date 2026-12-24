# hotdocs-criterion: sha256:8312dda205346e07fde82b220ea0cf3f282855eb2cce60119cd06084030f45fd
"""AC-MAN-004: node_checksum ignores original_file_path, reflects any other change."""

import copy
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column_dict(name, type_, description):
    return {
        "name": name,
        "type": type_,
        "nullable": False,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node_dict(original_file_path, customer_description):
    return {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column_dict("order_id", "bigint", "Order identifier"),
            _column_dict("customer_id", "bigint", customer_description),
        ],
        "primary_key": {
            "name": "pk_orders",
            "columns": ["order_id"],
            "enforcement": "auto",
        },
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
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
        "nodes": {node["unique_id"]: copy.deepcopy(node)},
    }


def _load_node(node):
    manifest = manifest_types.manifest_from_dict(_manifest_dict(node))
    nodes = field(manifest, "nodes")
    return nodes[node["unique_id"]]


def test_ac_man_004_checksum_ignores_original_file_path_only():
    node_a = _load_node(_node_dict("models/orders.yml", "Customer reference"))
    node_b = _load_node(_node_dict("models/other/orders_moved.yml", "Customer reference"))
    node_c = _load_node(_node_dict("models/orders.yml", "The ordering customer"))

    checksum_a = manifest_types.node_checksum(node_a)
    checksum_b = manifest_types.node_checksum(node_b)
    checksum_c = manifest_types.node_checksum(node_c)

    for checksum in (checksum_a, checksum_b, checksum_c):
        assert isinstance(checksum, str)
        assert CHECKSUM_RE.match(checksum), checksum

    assert checksum_a == checksum_b
    assert checksum_c != checksum_a