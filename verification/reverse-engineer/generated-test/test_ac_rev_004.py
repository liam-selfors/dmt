# hotdocs-criterion: sha256:f16824c2d0b3b4b6b5e09619c6c19c16f0a9e479f7cdf581030629ba1868de36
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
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


_NAME_RE = re.compile(r"""^\s*(?:-\s*)?name:\s*['"]?([^'"\s#]+)['"]?\s*$""", re.M)


def _names(text):
    return set(_NAME_RE.findall(text))


def test_fold_case_lower_lowercases_paths_and_names():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="lower")
    assert set(files.keys()) == {"core/orders.yml"}
    names = _names(files["core/orders.yml"])
    assert "orders" in names
    assert "id" in names
    assert "ORDERS" not in names
    assert "ID" not in names


def test_fold_case_preserve_keeps_catalog_case():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="preserve")
    assert set(files.keys()) == {"CORE/ORDERS.yml"}
    names = _names(files["CORE/ORDERS.yml"])
    assert "ORDERS" in names
    assert "ID" in names
    assert "orders" not in names
    assert "id" not in names