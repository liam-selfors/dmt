# hotdocs-criterion: sha256:c264e32c5c237125a06fc79b627663b45daafca0379be026ccceb396b0eac9ff
import importlib.util
import os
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


def _manifest_types():
    gen = next(p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _manifest():
    mt = _manifest_types()
    node = {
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
        "primary_key": {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": node},
    }
    return mt.manifest_from_dict(d)


BAD_CONFIGS = [
    {"rules": {"made-up": "warn"}},
    {"rules": {"max-columns": "loud"}},
    {"rules": {"max-columns": {"severity": "warn", "limit": 3}}},
    {"rules": {"naming-convention": {"case": "kebab"}}},
    {"rules": {"max-columns": {"max": 0}}},
    {"other": 1},
]


def test_lint_config_error_is_value_error():
    assert issubclass(model_linter.LintConfigError, ValueError)


@pytest.mark.parametrize("config", BAD_CONFIGS, ids=[
    "unknown-rule",
    "bad-severity",
    "unknown-option",
    "bad-case-value",
    "non-positive-max",
    "unknown-top-level-key",
])
def test_invalid_config_raises_lint_config_error(config):
    manifest = _manifest()
    with pytest.raises(model_linter.LintConfigError) as excinfo:
        model_linter.lint(manifest, config)
    assert str(excinfo.value).strip() != ""