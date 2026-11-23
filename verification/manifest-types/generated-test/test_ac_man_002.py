# hotdocs-criterion: sha256:a362c758af5d5a22aa511c10bed19ef4573d8ba2feab3d672a17168f854bc389
import copy

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _valid_node():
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
            {
                "name": "customer_id",
                "type": "bigint",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            }
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }


def _valid_manifest_dict():
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "abc-123",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": _valid_node()},
    }


def test_schema_version_2_raises_naming_version():
    d = _valid_manifest_dict()
    d["metadata"]["dmt_schema_version"] = 2
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.manifest_from_dict(d)
    assert "2" in str(excinfo.value)


def test_missing_metadata_raises():
    d = _valid_manifest_dict()
    del d["metadata"]
    with pytest.raises(manifest_types.ManifestFormatError):
        manifest_types.manifest_from_dict(d)


def test_node_missing_columns_raises():
    d = _valid_manifest_dict()
    del d["nodes"]["entity.shop.orders"]["columns"]
    with pytest.raises(manifest_types.ManifestFormatError):
        manifest_types.manifest_from_dict(d)


def test_manifest_format_error_is_value_error():
    assert issubclass(manifest_types.ManifestFormatError, ValueError)


def test_unknown_node_key_is_ignored():
    d = _valid_manifest_dict()
    d["nodes"]["entity.shop.orders"]["future_field"] = {"anything": [1, 2, 3]}
    original = copy.deepcopy(d)
    m = manifest_types.manifest_from_dict(d)
    assert m is not None
    nodes = field(m, "nodes")
    assert "entity.shop.orders" in nodes
    node = nodes["entity.shop.orders"]
    assert field(node, "unique_id") == "entity.shop.orders"
    assert field(node, "name") == "orders"
    assert field(node, "resource_type") == "entity"
    columns = field(node, "columns")
    assert len(columns) == 1
    assert field(columns[0], "name") == "customer_id"
    # Input should still be the same shape we passed in (not required, but sanity)
    assert d["nodes"]["entity.shop.orders"]["future_field"] == original["nodes"]["entity.shop.orders"]["future_field"]