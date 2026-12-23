# hotdocs-criterion: sha256:9377b67c4aa937c026a61f0833051e095b708ef7e0a5e51979ee7d6eae326738
"""AC-REV-005: two tables whose names fold to the same name, even in
different schemas, make to_model_files raise ReverseEngineerError naming
both tables."""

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


def _find_gen_dir():
    here = Path(reverse_engineer.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    for p in here.parents:
        if (p / "gen").is_dir():
            return p / "gen"
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        return cwd_gen
    raise RuntimeError("cannot locate gen directory")


def _load_manifest_types():
    module_name = "manifest_types"
    base = _find_gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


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


def _catalog(mt):
    nodes = {
        "table.core.orders": _table_node("table.core.orders", "core", "orders"),
        "table.sales.orders": _table_node("table.sales.orders", "sales", "orders"),
    }
    data = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(data)


def test_ac_rev_005_same_name_in_two_schemas_raises():
    mt = _load_manifest_types()
    catalog = _catalog(mt)

    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.to_model_files(catalog)

    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert "core.orders" in message
    assert "sales.orders" in message