# hotdocs-criterion: sha256:975784db16fea87d8633d50c0886423bcf5cba39946a04779a16466fdaef33a5
import importlib.util
import sys
from pathlib import Path

import pytest

import model_linter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    here = Path(model_linter.__file__).resolve()
    gen = next((p for p in here.parents if p.name == "gen"), None)
    candidates = []
    if gen is not None:
        candidates.append(gen / "manifest-types")
    for parent in here.parents:
        candidates.append(parent / "gen" / "manifest-types")
    for base in candidates:
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), "manifest_types")
        if pkg.is_file():
            return load_module(str(pkg), "manifest_types")
    raise RuntimeError("manifest-types component not found")


def _manifest_dict():
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": {
                "unique_id": "entity.shop.orders",
                "resource_type": "entity",
                "package": "shop",
                "name": "orders",
                "database": None,
                "schema": "core",
                "source_name": None,
                "description": "Orders placed by customers",
                "subject_area": None,
                "tags": [],
                "owner": None,
                "meta": {},
                "columns": [
                    {
                        "name": "order_id",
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
                "primary_key": {
                    "name": "pk_orders",
                    "columns": ["order_id"],
                    "enforcement": "auto",
                },
                "unique_keys": [],
                "foreign_keys": [],
                "checks": [],
                "indexes": [],
                "physical": {},
                "grants": [],
                "renamed_from": None,
                "original_file_path": "models/orders.yml",
            }
        },
    }


@pytest.fixture(scope="module")
def manifest():
    mt = _load_manifest_types()
    return mt.manifest_from_dict(_manifest_dict())


BAD_CONFIGS = [
    pytest.param({"rules": {"made-up": "warn"}}, id="unknown-rule"),
    pytest.param({"rules": {"max-columns": "loud"}}, id="bad-severity"),
    pytest.param(
        {"rules": {"max-columns": {"severity": "warn", "limit": 3}}},
        id="unknown-option",
    ),
    pytest.param(
        {"rules": {"naming-convention": {"case": "kebab"}}}, id="bad-case-value"
    ),
    pytest.param({"rules": {"max-columns": {"max": 0}}}, id="non-positive-max"),
    pytest.param({"other": 1}, id="unknown-top-level-key"),
]


def test_lint_config_error_is_value_error():
    assert issubclass(model_linter.LintConfigError, ValueError)


@pytest.mark.parametrize("config", BAD_CONFIGS)
def test_invalid_config_raises_lint_config_error(manifest, config):
    with pytest.raises(model_linter.LintConfigError) as excinfo:
        model_linter.lint(manifest, config)
    assert str(excinfo.value).strip() != ""