# hotdocs-criterion: sha256:e2c88b75242f5de9afc32dd30a41fe9d7bba87a3c2f153fb082005db5674911b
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _manifest():
    mt = _manifest_types()
    node = mt.Node(
        unique_id="entity.shop.Order",
        resource_type="entity",
        package="shop",
        name="Order",
        schema="core",
        description="",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        primary_key=None,
        original_file_path="models/order.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.Order": node},
    )


def test_ac_lint_007_false_severity_turns_rule_off():
    manifest = _manifest()
    findings = model_linter.lint(
        manifest,
        {"rules": {"naming-convention": False, "require-description": {"severity": False}}},
    )
    rules_found = [field(f, "rule") for f in findings]
    assert "naming-convention" not in rules_found
    assert "require-description" not in rules_found
    assert "require-primary-key" in rules_found


def test_ac_lint_007_true_severity_raises():
    manifest = _manifest()
    with pytest.raises(model_linter.LintConfigError) as excinfo:
        model_linter.lint(manifest, {"rules": {"naming-convention": True}})
    assert "naming-convention" in str(excinfo.value)


def test_ac_lint_007_true_severity_in_mapping_raises():
    manifest = _manifest()
    with pytest.raises(model_linter.LintConfigError) as excinfo:
        model_linter.lint(manifest, {"rules": {"naming-convention": {"severity": True}}})
    assert "naming-convention" in str(excinfo.value)