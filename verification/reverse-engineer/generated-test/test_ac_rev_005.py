# hotdocs-criterion: sha256:2bd8757170d21f7e70c659c37c2657313426a0e4b516497d1a8d8046f4b589dd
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


def _manifest_types():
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
            _column("amount", "decimal(10,2)", True),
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


def test_ac_rev_005_same_name_in_two_schemas_raises():
    mt = _manifest_types()
    core = _table_node("core", "orders")
    sales = _table_node("sales", "orders")
    catalog_dict = {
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
    catalog = mt.manifest_from_dict(catalog_dict)

    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.to_model_files(catalog)

    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert "core.orders" in message
    assert "sales.orders" in message