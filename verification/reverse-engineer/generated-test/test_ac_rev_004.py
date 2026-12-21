# hotdocs-criterion: sha256:2e5f4b79372800b9aab7429b790bd48ec16983c84acc16469fdb514c788638c3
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
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.CORE.ORDERS": {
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
        },
    }
    return mt.manifest_from_dict(d)


_NAME_RE = re.compile(
    r"""(?:^|[\s{,\-])name\s*:\s*['"]?([A-Za-z_][A-Za-z0-9_$]*)['"]?""",
    re.MULTILINE,
)


def _names(text):
    return set(_NAME_RE.findall(text))


def test_fold_case_lower_lowercases_paths_and_names():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="lower")
    assert isinstance(files, dict)
    assert set(files.keys()) == {"core/orders.yml"}
    text = files["core/orders.yml"]
    assert isinstance(text, str)
    names = _names(text)
    assert "orders" in names
    assert "id" in names
    assert "ORDERS" not in names
    assert "ID" not in names
    assert "ORDERS" not in text
    assert "CORE" not in text


def test_fold_case_preserve_keeps_catalog_case():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="preserve")
    assert isinstance(files, dict)
    assert set(files.keys()) == {"CORE/ORDERS.yml"}
    text = files["CORE/ORDERS.yml"]
    assert isinstance(text, str)
    names = _names(text)
    assert "ORDERS" in names
    assert "ID" in names
    assert "orders" not in names
    assert "id" not in names