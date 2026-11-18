# hotdocs-criterion: sha256:458ad2295230363c5d26a357f84a355869deca258ab686d3778952e2c49ed0c8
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
        (p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    if gen is None:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    if flat.is_file():
        return load_module(str(flat), "manifest_types")
    if pkg.is_file():
        return load_module(str(pkg), "manifest_types")
    return None


def _catalog_dict():
    column = {
        "name": "ID",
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
        "columns": [column],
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
    return {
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
        "nodes": {"table.CORE.ORDERS": node},
    }


def _catalog():
    mt = _manifest_types()
    d = _catalog_dict()
    if mt is not None:
        return mt.manifest_from_dict(d)
    return d


def _has_name(text, value):
    pattern = r"name:\s*['\"]?" + re.escape(value) + r"['\"]?\s*$"
    return re.search(pattern, text, re.MULTILINE) is not None


def test_fold_case_lower_lowercases_paths_and_names():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="lower")
    assert set(files.keys()) == {"core/orders.yml"}
    text = files["core/orders.yml"]
    assert isinstance(text, str)
    assert _has_name(text, "orders")
    assert _has_name(text, "id")
    assert "ORDERS" not in text
    assert not _has_name(text, "ID")


def test_fold_case_preserve_keeps_catalog_case():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="preserve")
    assert set(files.keys()) == {"CORE/ORDERS.yml"}
    text = files["CORE/ORDERS.yml"]
    assert isinstance(text, str)
    assert _has_name(text, "ORDERS")
    assert _has_name(text, "ID")
    assert not _has_name(text, "orders")
    assert not _has_name(text, "id")