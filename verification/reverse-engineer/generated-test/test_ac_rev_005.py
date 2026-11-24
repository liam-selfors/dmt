# hotdocs-criterion: sha256:29b425729b6f021e8dd1a806326c6a46c4c86a68df261c4d70dd7f996c927e4f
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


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
            {
                "name": "order_id",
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
    mt = _load_manifest_types()
    core = _table_node("core", "orders")
    sales = _table_node("sales", "orders")
    d = {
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
    return mt.manifest_from_dict(d)


def test_ac_rev_005_same_table_name_in_two_schemas_raises():
    catalog = _catalog()
    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.to_model_files(catalog)
    message = str(excinfo.value)
    assert "core.orders" in message
    assert "sales.orders" in message


def test_ac_rev_005_error_is_value_error():
    catalog = _catalog()
    with pytest.raises(ValueError):
        reverse_engineer.to_model_files(catalog)