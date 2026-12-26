# hotdocs-criterion: sha256:1d6e752bc9b28459d3b1d3aea04af169430401a675ee088cd0083fa2a356477c
"""AC-REV-004: fold_case "lower" lower-cases names and paths; "preserve" keeps them."""

import importlib.util
import re
import sys
from pathlib import Path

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
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _catalog():
    mt = _manifest_types()
    node = {
        "unique_id": "table.CORE.ORDERS",
        "resource_type": "table",
        "package": None,
        "name": "ORDERS",
        "database": None,
        "schema": "CORE",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "ID",
                "type": "bigint",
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
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    data = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.CORE.ORDERS": node},
    }
    return mt.manifest_from_dict(data)


def _has_name(text, name):
    pattern = r"(?m)^[\s-]*name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$"
    return re.search(pattern, text) is not None


def test_ac_rev_004_fold_case_lower_and_preserve():
    catalog = _catalog()

    lower = reverse_engineer.to_model_files(catalog, fold_case="lower")
    assert set(lower.keys()) == {"core/orders.yml"}
    text = lower["core/orders.yml"]
    assert _has_name(text, "orders")
    assert _has_name(text, "id")
    assert not _has_name(text, "ORDERS")
    assert not _has_name(text, "ID")

    preserve = reverse_engineer.to_model_files(catalog, fold_case="preserve")
    assert set(preserve.keys()) == {"CORE/ORDERS.yml"}
    text = preserve["CORE/ORDERS.yml"]
    assert _has_name(text, "ORDERS")
    assert _has_name(text, "ID")
    assert not _has_name(text, "orders")
    assert not _has_name(text, "id")