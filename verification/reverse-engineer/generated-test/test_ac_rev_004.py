# hotdocs-criterion: sha256:49dff824be002f2c82d24afcf3f7705b2ab16c424d2a325e5907879235c65e11
"""AC-REV-004: fold_case "lower" lower-cases every name (paths included);
"preserve" keeps names as the catalog has them."""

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


def _load_manifest_types():
    module_name = "manifest_types"
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    candidates = []
    repo_gen = gen.parent / "gen" / "manifest-types"
    candidates.append(repo_gen)
    flat = None
    for base in candidates:
        if (base / (module_name + ".py")).is_file():
            flat = base / (module_name + ".py")
            break
        if (base / module_name / "__init__.py").is_file():
            flat = base / module_name / "__init__.py"
            break
    assert flat is not None, "manifest-types module not found under gen/"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == flat.resolve():
            return existing
    return load_module(str(flat), module_name)


def _catalog():
    mt = _load_manifest_types()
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


_NAME_RE = re.compile(r"""^\s*(?:-\s*)?name:\s*['"]?([A-Za-z_][A-Za-z0-9_$]*)['"]?\s*$""", re.M)
_SCHEMA_RE = re.compile(r"""^\s*(?:-\s*)?schema:\s*['"]?([A-Za-z_][A-Za-z0-9_$]*)['"]?\s*$""", re.M)


def _names(text):
    return _NAME_RE.findall(text)


def test_fold_case_lower_lowercases_names_and_paths():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="lower")
    assert isinstance(files, dict)
    assert set(files.keys()) == {"core/orders.yml"}
    text = files["core/orders.yml"]
    names = _names(text)
    assert "orders" in names
    assert "id" in names
    assert "ORDERS" not in names
    assert "ID" not in names
    for n in names:
        assert n == n.lower(), "name not lower-cased: " + repr(n)
    for s in _SCHEMA_RE.findall(text):
        assert s == "core"


def test_fold_case_preserve_keeps_catalog_names():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="preserve")
    assert isinstance(files, dict)
    assert set(files.keys()) == {"CORE/ORDERS.yml"}
    text = files["CORE/ORDERS.yml"]
    names = _names(text)
    assert "ORDERS" in names
    assert "ID" in names
    assert "orders" not in names
    assert "id" not in names
    for s in _SCHEMA_RE.findall(text):
        assert s == "CORE"