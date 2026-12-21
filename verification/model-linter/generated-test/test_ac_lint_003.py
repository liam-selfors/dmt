# hotdocs-criterion: sha256:4001d5de25e552cd2a50d206c3b4eb600698b4a678b251b30a094be8d974f681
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


def _find_manifest_types_path():
    candidates = []
    for parent in Path(model_linter.__file__).resolve().parents:
        if parent.name == "gen":
            candidates.append(parent)
    candidates.append(Path.cwd() / "gen")
    for gen in candidates:
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        if flat.is_file():
            return flat
        pkg = base / "manifest_types" / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("manifest-types not found")


def _manifest_types():
    path = _find_manifest_types_path()
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _build_manifest():
    mt = _manifest_types()
    column = mt.Column(name="order_id", type="bigint", nullable=False)
    pk = mt.KeyConstraint(name="pk_orders", columns=["order_id"])
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Orders placed by customers",
        columns=[column],
        primary_key=pk,
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": node},
    )


BAD_CONFIGS = [
    {"rules": {"made-up": "warn"}},
    {"rules": {"max-columns": "loud"}},
    {"rules": {"max-columns": {"severity": "warn", "limit": 3}}},
    {"rules": {"naming-convention": {"case": "kebab"}}},
    {"rules": {"max-columns": {"max": 0}}},
    {"other": 1},
]


@pytest.mark.parametrize(
    "config",
    BAD_CONFIGS,
    ids=[
        "unknown-rule",
        "bad-severity",
        "unknown-option",
        "bad-case-value",
        "max-not-positive",
        "unknown-top-level-key",
    ],
)
def test_ac_lint_003_invalid_config_raises(config):
    manifest = _build_manifest()
    with pytest.raises(model_linter.LintConfigError):
        model_linter.lint(manifest, config)


def test_ac_lint_003_error_is_value_error():
    assert issubclass(model_linter.LintConfigError, ValueError)