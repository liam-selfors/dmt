# hotdocs-criterion: sha256:b4d552cead53b45f630b172523f6576c15a6b1fb326ea77050efacce4410499f
"""AC-REV-005: two tables whose names fold to the same name, even in
different schemas, make to_model_files raise ReverseEngineerError naming both."""

import importlib.util
import os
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


def _gen_dir():
    for p in Path(reverse_engineer.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return Path(os.getcwd()) / "gen"


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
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
            _column("amount", "decimal(12,2)", True),
        ],
        "primary_key": {
            "name": "pk_" + schema + "_" + name,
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
    mt = _manifest_types()
    data = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.orders": _table_node("table.core.orders", "core", "orders"),
            "table.sales.orders": _table_node("table.sales.orders", "sales", "orders"),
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