# hotdocs-criterion: sha256:a76c3f5a1f02f4afc8d434982bf4d2c26f712fcfb7696035e0199f429940a04a
import copy

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_text, nullable):
    return {
        "name": name,
        "type": type_text,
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


def _node():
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
            _column("order_id", "bigint", False),
            _column("amount", "decimal(12,2)", True),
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
        "original_file_path": "models/orders.yml",
    }


def _valid_manifest_dict():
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
        "nodes": {"entity.shop.orders": _node()},
    }


def test_version_2_raises_naming_version():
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

    nodes = field(m, "nodes")
    assert "entity.shop.orders" in nodes
    node = nodes["entity.shop.orders"]
    assert field(node, "unique_id") == "entity.shop.orders"
    assert field(node, "resource_type") == "entity"
    assert field(node, "name") == "orders"
    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["order_id", "amount"]
    # The input dict is not expected to be needed again, but loading
    # should not have failed on the extra key.
    assert original["nodes"]["entity.shop.orders"]["future_field"] == {
        "anything": [1, 2, 3]
    }