# hotdocs-criterion: sha256:c49b695db670d523841517fcde5a836dfe114b5a4c812ae1db8c76ff90f6400a
import importlib.util
import os
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name):
    return {
        "name": name,
        "type": "integer",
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


def _node(unique_id, name, meta):
    return {
        "unique_id": unique_id,
        "resource_type": "table",
        "package": None,
        "name": name,
        "database": None,
        "schema": "shop",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": meta,
        "columns": [_column("id")],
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
    clash = ['shop."Orders"', "shop.orders"]
    data = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.shop.customer": _node("table.shop.customer", "customer", {}),
            "table.shop.Orders": _node("table.shop.Orders", "Orders", {"case_clash": list(clash)}),
            "table.shop.orders": _node("table.shop.orders", "orders", {"case_clash": list(clash)}),
        },
    }
    return mt.manifest_from_dict(data)


def test_ac_rev_010_case_clash_tables_are_skipped_and_reported():
    catalog = _catalog()

    files = reverse_engineer.to_model_files(catalog)
    assert isinstance(files, dict)
    assert sorted(files.keys()) == ["shop/customer.yml"]

    skipped = reverse_engineer.skipped_tables(catalog)
    assert list(skipped) == [
        'tables shop."Orders", shop.orders differ only in case; dmt can\'t manage them, so neither was imported'
    ]