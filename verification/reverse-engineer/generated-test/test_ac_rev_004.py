# hotdocs-criterion: sha256:6e4752341fcbdd20d258307b8bfd1db1e0f90ceb79cd36532a280317fe1e8daf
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
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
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
    return mt.manifest_from_dict(d)


def _has_name(text, name):
    pattern = r"name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$"
    return re.search(pattern, text, re.MULTILINE) is not None


def test_fold_case_lower():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="lower")
    assert list(files.keys()) == ["core/orders.yml"]
    text = files["core/orders.yml"]
    assert isinstance(text, str)
    assert _has_name(text, "orders")
    assert _has_name(text, "id")
    assert not _has_name(text, "ORDERS")
    assert not _has_name(text, "ID")
    assert "ORDERS" not in text
    assert "CORE" not in text


def test_fold_case_preserve():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="preserve")
    assert list(files.keys()) == ["CORE/ORDERS.yml"]
    text = files["CORE/ORDERS.yml"]
    assert isinstance(text, str)
    assert _has_name(text, "ORDERS")
    assert _has_name(text, "ID")
    assert not _has_name(text, "orders")
    assert not _has_name(text, "id")


def test_fold_case_default_is_preserve():
    files = reverse_engineer.to_model_files(_catalog())
    assert list(files.keys()) == ["CORE/ORDERS.yml"]