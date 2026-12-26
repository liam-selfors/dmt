# hotdocs-criterion: sha256:869f311eca562e130468d488fd300f5ea5dd728dc6865ec1e6570a8e1e5e4717
import copy

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


NODE_ID = "entity.shop.orders"


def valid_manifest_dict():
    metadata = {
        "dmt_schema_version": 1,
        "dmt_version": manifest_types.dmt_version(),
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "00000000-0000-0000-0000-000000000000",
    }
    node = {
        "unique_id": NODE_ID,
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
    return {
        "metadata": metadata,
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {NODE_ID: node},
    }


def test_baseline_valid_dict_loads():
    m = manifest_types.manifest_from_dict(valid_manifest_dict())
    assert NODE_ID in field(m, "nodes")


def test_schema_version_2_raises_naming_version():
    d = valid_manifest_dict()
    d["metadata"]["dmt_schema_version"] = 2
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.manifest_from_dict(d)
    assert "2" in str(excinfo.value)


def test_missing_metadata_raises():
    d = valid_manifest_dict()
    del d["metadata"]
    with pytest.raises(manifest_types.ManifestFormatError):
        manifest_types.manifest_from_dict(d)


def test_node_missing_columns_raises():
    d = valid_manifest_dict()
    del d["nodes"][NODE_ID]["columns"]
    with pytest.raises(manifest_types.ManifestFormatError):
        manifest_types.manifest_from_dict(d)


def test_manifest_format_error_is_value_error():
    assert issubclass(manifest_types.ManifestFormatError, ValueError)


def test_unknown_node_key_is_ignored():
    d = valid_manifest_dict()
    d["nodes"][NODE_ID]["future_field"] = {"anything": [1, 2, 3]}
    original = copy.deepcopy(d)
    m = manifest_types.manifest_from_dict(d)
    nodes = field(m, "nodes")
    assert NODE_ID in nodes
    node = nodes[NODE_ID]
    assert field(node, "unique_id") == NODE_ID
    assert field(node, "name") == "orders"
    assert field(node, "resource_type") == "entity"
    columns = field(node, "columns")
    assert len(columns) == 1
    assert field(columns[0], "name") == "customer_id"
    assert d == original or "future_field" in d["nodes"][NODE_ID]