# hotdocs-criterion: sha256:005e242a42705b0768a70cb96d4d92c6b9c25aa9dac4a5ebd3f25b9c63bc8e86
import importlib.util
import sys
import types
from pathlib import Path

import pytest

import model_linter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _find_manifest_types():
    gen = next(
        (p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen"),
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
        "nodes": {},
    }


@pytest.fixture(scope="module")
def manifest():
    mt = _find_manifest_types()
    if mt is not None and hasattr(mt, "manifest_from_dict"):
        return mt.manifest_from_dict(_manifest_dict())
    d = _manifest_dict()
    return types.SimpleNamespace(**d)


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


@pytest.mark.parametrize(
    "config",
    BAD_CONFIGS,
    ids=[
        "unknown-rule",
        "bad-severity",
        "unknown-option",
        "bad-case-value",
        "non-positive-max",
        "unknown-top-level-key",
    ],
)
def test_ac_lint_003_invalid_config_raises(manifest, config):
    with pytest.raises(model_linter.LintConfigError):
        model_linter.lint(manifest, config)