# hotdocs-criterion: sha256:df759820050dcb072a4a086f461aef085ad0cb777030398b7babd9026f969a01
import copy

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column():
    return {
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
        "columns": [_column()],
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


def _valid_dict():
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
        "nodes": {"entity.shop.orders": _node()},
    }


def test_ac_man_002_rejects_bad_dicts_and_ignores_unknown_node_keys():
    assert issubclass(manifest_types.ManifestFormatError, ValueError)

    # Schema version 2
    d_v2 = _valid_dict()
    d_v2["metadata"]["dmt_schema_version"] = 2
    with pytest.raises(manifest_types.ManifestFormatError) as exc_info:
        manifest_types.manifest_from_dict(d_v2)
    assert "2" in str(exc_info.value)

    # No metadata at all
    d_no_meta = _valid_dict()
    del d_no_meta["metadata"]
    with pytest.raises(manifest_types.ManifestFormatError):
        manifest_types.manifest_from_dict(d_no_meta)

    # Node missing "columns"
    d_no_cols = _valid_dict()
    del d_no_cols["nodes"]["entity.shop.orders"]["columns"]
    with pytest.raises(manifest_types.ManifestFormatError):
        manifest_types.manifest_from_dict(d_no_cols)

    # Valid dict whose node has an extra unknown key loads without error
    d_extra = _valid_dict()
    d_extra["nodes"]["entity.shop.orders"]["future_field"] = {"anything": [1, 2]}
    original = copy.deepcopy(d_extra)
    m = manifest_types.manifest_from_dict(d_extra)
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
    # Input dict is not required to change; sanity check it still holds the extra key
    assert original["nodes"]["entity.shop.orders"]["future_field"] == {"anything": [1, 2]}