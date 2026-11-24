# hotdocs-criterion: sha256:8a93d0d9e670feb42ebf5daa24432a767886085aed001baeca4b9f9d50414641
import importlib.util
import sys
from pathlib import Path

import pytest

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(path, "manifest_types")


def _column(name, type_, nullable):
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


def _table_node(unique_id, schema, name):
    return {
        "unique_id": unique_id,
        "resource_type": "table",
        "package": None,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("order_id", "bigint", False),
            _column("amount", "integer", True),
        ],
        "primary_key": {
            "name": "pk_" + name,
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
        "original_file_path": None,
    }


def _catalog():
    manifest_types = _load_manifest_types()
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.orders": _table_node("table.core.orders", "core", "orders"),
            "table.sales.orders": _table_node("table.sales.orders", "sales", "orders"),
        },
    }
    return manifest_types.manifest_from_dict(d)


def test_ac_rev_005_same_table_name_in_two_schemas_raises():
    catalog = _catalog()
    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.to_model_files(catalog)
    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert "core.orders" in message
    assert "sales.orders" in message