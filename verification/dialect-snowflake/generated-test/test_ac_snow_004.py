# hotdocs-criterion: sha256:fb4d7f34d0196ea5101f7486e2c03ef4debffdcdc3cd40bf968623588692ad4e
import copy
import dataclasses
import importlib.util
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _build_node():
    manifest_types = _load_dependency("manifest-types")
    manifest_dict = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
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
                "grants": [{"privilege": "select", "to": ["analyst"]}],
                "renamed_from": None,
                "original_file_path": "models/orders.yml",
            }
        },
    }
    manifest = manifest_types.manifest_from_dict(manifest_dict)
    nodes = field(manifest, "nodes")
    return nodes["entity.shop.orders"]


def _with_default(column, default):
    if dataclasses.is_dataclass(column):
        return dataclasses.replace(column, default=default)
    new = copy.deepcopy(column)
    new["default"] = default
    return new


def _is_unsupported_operation(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


def test_ac_snow_004_grant_revoke_and_alter_column_default():
    d = dialect_snowflake.dialect()
    node = _build_node()
    grant = field(node, "grants")[0]
    status = field(node, "columns")[0]
    assert field(status, "default") is None

    assert list(d.grant(node, grant)) == [
        "GRANT SELECT ON TABLE core.orders TO ROLE analyst"
    ]
    assert list(d.revoke(node, grant)) == [
        "REVOKE SELECT ON TABLE core.orders FROM ROLE analyst"
    ]
    assert list(d.alter_column_default(node, status)) == [
        "ALTER TABLE core.orders ALTER COLUMN status DROP DEFAULT"
    ]

    status_with_default = _with_default(status, "'x'")
    with pytest.raises(ValueError) as excinfo:
        d.alter_column_default(node, status_with_default)
    assert _is_unsupported_operation(excinfo.value), type(excinfo.value)