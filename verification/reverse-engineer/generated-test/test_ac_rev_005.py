# hotdocs-criterion: sha256:aa646eb3ca2c10d7dacb94b4780bc6013eb63acea5da4ebd37ae22879b7976ca
"""AC-REV-005: tables core.orders and sales.orders fold to the same entity
name, so to_model_files raises ReverseEngineerError naming both."""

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
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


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


def _table_node(schema, name):
    return {
        "unique_id": "table." + schema + "." + name,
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
        "primary_key": None,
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
    mt = _load_manifest_types()
    core = _table_node("core", "orders")
    sales = _table_node("sales", "orders")
    data = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            core["unique_id"]: core,
            sales["unique_id"]: sales,
        },
    }
    return mt.manifest_from_dict(data)


def test_same_table_name_in_two_schemas_raises():
    catalog = _catalog()
    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.to_model_files(catalog)
    message = str(excinfo.value)
    assert "core.orders" in message
    assert "sales.orders" in message


def test_error_is_a_value_error():
    assert issubclass(reverse_engineer.ReverseEngineerError, ValueError)