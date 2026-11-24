# hotdocs-criterion: sha256:4e52271bca7960d184265c7b0bfa237bbdd9d5dd69e7dc240f1054f967c34e67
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


def _load_manifest_types():
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _column(name):
    return {
        "name": name,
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


def _catalog(mt):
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
        "columns": [_column("ID")],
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
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.CORE.ORDERS": node},
    }
    return mt.manifest_from_dict(d)


def _has_name(text, value):
    pattern = r"name:\s*['\"]?" + re.escape(value) + r"['\"]?\s*(?=[,}\]\r\n]|$)"
    return re.search(pattern, text, re.MULTILINE) is not None


def test_ac_rev_004_fold_case_lower_and_preserve():
    mt = _load_manifest_types()

    lower = reverse_engineer.to_model_files(_catalog(mt), fold_case="lower")
    assert isinstance(lower, dict)
    assert list(lower.keys()) == ["core/orders.yml"]
    lower_text = lower["core/orders.yml"]
    assert _has_name(lower_text, "orders")
    assert _has_name(lower_text, "id")
    assert not _has_name(lower_text, "ORDERS")
    assert not _has_name(lower_text, "ID")
    assert "CORE" not in lower_text

    preserve = reverse_engineer.to_model_files(_catalog(mt), fold_case="preserve")
    assert isinstance(preserve, dict)
    assert list(preserve.keys()) == ["CORE/ORDERS.yml"]
    preserve_text = preserve["CORE/ORDERS.yml"]
    assert _has_name(preserve_text, "ORDERS")
    assert _has_name(preserve_text, "ID")
    assert not _has_name(preserve_text, "orders")
    assert not _has_name(preserve_text, "id")