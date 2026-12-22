# hotdocs-criterion: sha256:2e586f8e8bca74d2986ac2c6800337413417739a45d88e761e224d36ba6cece5
import importlib.util
import sys
from pathlib import Path

import model_linter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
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


def _build_manifest():
    mt = _load_manifest_types()
    columns = [
        mt.Column(name="id", type="bigint"),
        mt.Column(name="email", type="string", description=""),
    ]
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="",
        owner=None,
        columns=columns,
        primary_key=None,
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


def test_ac_lint_001_default_rules_findings():
    manifest = _build_manifest()

    findings = model_linter.lint(manifest, None)
    findings = list(findings)

    got = {
        (
            field(f, "rule"),
            field(f, "severity"),
            field(f, "node"),
            field(f, "column"),
        )
        for f in findings
    }
    expected = {
        ("require-primary-key", "error", "entity.shop.orders", None),
        ("require-description", "warn", "entity.shop.orders", None),
        ("pii-classification", "warn", "entity.shop.orders", "email"),
    }
    assert got == expected
    assert len(findings) == 3

    rules_seen = [field(f, "rule") for f in findings]
    assert "require-owner" not in rules_seen

    for f in findings:
        message = field(f, "message")
        assert isinstance(message, str)
        assert "orders" in message
        if field(f, "column") is not None:
            assert field(f, "column") in message