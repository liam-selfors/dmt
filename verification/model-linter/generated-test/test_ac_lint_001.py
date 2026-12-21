# hotdocs-criterion: sha256:aa54b6d73548bcb452afa32573bd9d940ef8c464034280379b6c7fae466078d5
"""AC-LINT-001: lint applies default rules to an entity with no key,
no description, no owner and an unclassified PII column."""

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


def _manifest_types():
    gen = next(
        p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, description=""):
    return {
        "name": name,
        "type": type_,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _build_manifest():
    mt = _manifest_types()
    node = {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint"),
            _column("email", "string", ""),
        ],
        "primary_key": None,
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


def test_ac_lint_001_default_rules_findings():
    manifest = _build_manifest()

    findings = model_linter.lint(manifest, None)
    findings = list(findings)

    got = sorted(
        (
            field(f, "rule"),
            field(f, "severity"),
            field(f, "node"),
            "" if field(f, "column") is None else field(f, "column"),
            field(f, "column") is None,
        )
        for f in findings
    )
    expected = sorted(
        [
            ("require-primary-key", "error", "entity.shop.orders", "", True),
            ("require-description", "warn", "entity.shop.orders", "", True),
            ("pii-classification", "warn", "entity.shop.orders", "email", False),
        ]
    )
    assert got == expected, findings

    assert not any(field(f, "rule") == "require-owner" for f in findings)

    for f in findings:
        message = field(f, "message")
        assert isinstance(message, str)
        assert "orders" in message
        if field(f, "rule") == "pii-classification":
            assert "email" in message