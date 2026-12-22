# hotdocs-criterion: sha256:2e5f4b79372800b9aab7429b790bd48ec16983c84acc16469fdb514c788638c3
"""AC-REV-004: fold_case "lower" lower-cases every name (paths included);
"preserve" keeps the catalog's case."""

import importlib.util
import os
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


def _gen_dir():
    return next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _catalog():
    manifest_types = _load_dependency("manifest-types")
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
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.CORE.ORDERS": node},
    }
    return manifest_types.manifest_from_dict(data)


def _has_name(text, name):
    pattern = r"name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$"
    return re.search(pattern, text, re.MULTILINE) is not None


def test_fold_case_lower_lowercases_names_and_paths():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="lower")
    assert set(files.keys()) == {"core/orders.yml"}
    text = files["core/orders.yml"]
    assert isinstance(text, str)
    assert _has_name(text, "orders"), text
    assert _has_name(text, "id"), text
    assert not _has_name(text, "ORDERS"), text
    assert not _has_name(text, "ID"), text
    assert re.search(r"\bORDERS\b", text) is None, text
    assert re.search(r"\bCORE\b", text) is None, text
    assert re.search(r"\bID\b", text) is None, text


def test_fold_case_preserve_keeps_catalog_case():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="preserve")
    assert set(files.keys()) == {"CORE/ORDERS.yml"}
    text = files["CORE/ORDERS.yml"]
    assert isinstance(text, str)
    assert _has_name(text, "ORDERS"), text
    assert _has_name(text, "ID"), text
    assert not _has_name(text, "orders"), text
    assert not _has_name(text, "id"), text