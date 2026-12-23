# hotdocs-criterion: sha256:8219688459334815ab3c01b7129f19c6741dd0e170eaa92ed25200487f710a99
import importlib.util
import re
import sys
from pathlib import Path

import reverse_engineer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _find_dependency_path(slug, module_name):
    here = Path(reverse_engineer.__file__).resolve()
    candidates = []
    for parent in here.parents:
        if parent.name == "gen":
            candidates.append(parent)
    cwd = Path.cwd().resolve()
    for parent in [cwd] + list(cwd.parents):
        if (parent / "gen").is_dir():
            candidates.append(parent / "gen")
    for gen in candidates:
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("cannot locate dependency " + slug)


def _manifest_types():
    module_name = "manifest_types"
    path = _find_dependency_path("manifest-types", module_name)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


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
    pattern = r"(^|\s|-\s*|\{\s*|,\s*)name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*(,|\}|$)"
    return re.search(pattern, text, re.MULTILINE) is not None


def test_fold_case_lower():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="lower")
    assert set(files.keys()) == {"core/orders.yml"}
    text = files["core/orders.yml"]
    assert _has_name(text, "orders")
    assert _has_name(text, "id")
    assert not _has_name(text, "ORDERS")
    assert not _has_name(text, "ID")
    assert "ORDERS" not in text
    assert "CORE" not in text


def test_fold_case_preserve():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="preserve")
    assert set(files.keys()) == {"CORE/ORDERS.yml"}
    text = files["CORE/ORDERS.yml"]
    assert _has_name(text, "ORDERS")
    assert _has_name(text, "ID")
    assert not _has_name(text, "orders")
    assert not _has_name(text, "id")