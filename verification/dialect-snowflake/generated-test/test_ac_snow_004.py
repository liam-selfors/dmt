# hotdocs-criterion: sha256:6678c8922d9bca0bcfbb601a6134ca2a9686664750ed2f7147b7ee62a5e74b8b
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_snowflake


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _get_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _orders_node(default):
    mt = _get_dep("manifest-types")
    manifest_dict = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "snowflake",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": {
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
                        "name": "status",
                        "type": "string(10)",
                        "nullable": True,
                        "default": default,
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
                "grants": [{"privilege": "select", "to": ["analyst"]}],
                "renamed_from": None,
                "original_file_path": "models/orders.yml",
            }
        },
    }
    manifest = mt.manifest_from_dict(manifest_dict)
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    column = field(node, "columns")[0]
    grant = field(node, "grants")[0]
    return node, column, grant


def test_ac_snow_004_grant_revoke_and_alter_column_default():
    d = dialect_snowflake.dialect()

    node, column, grant = _orders_node(None)

    assert list(d.grant(node, grant)) == [
        "GRANT SELECT ON TABLE core.orders TO ROLE analyst"
    ]
    assert list(d.revoke(node, grant)) == [
        "REVOKE SELECT ON TABLE core.orders FROM ROLE analyst"
    ]
    assert list(d.alter_column_default(node, column)) == [
        "ALTER TABLE core.orders ALTER COLUMN status DROP DEFAULT"
    ]

    node2, column2, _ = _orders_node("'x'")
    with pytest.raises(Exception) as excinfo:
        d.alter_column_default(node2, column2)
    assert any(
        c.__name__ == "UnsupportedOperation" for c in type(excinfo.value).__mro__
    ), "expected UnsupportedOperation, got " + repr(type(excinfo.value))
    assert isinstance(excinfo.value, ValueError)