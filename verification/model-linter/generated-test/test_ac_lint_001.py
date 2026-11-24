# hotdocs-criterion: sha256:eeee7d3bdf877cf52534b8dbcf123411738e21d36139ff5fae5f622f8e5a8b69
import importlib.util
import os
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
    gen = next(p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, description):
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


def _manifest_dict():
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
            _column("id", "bigint", ""),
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
        "nodes": {"entity.shop.orders": node},
    }


def test_ac_lint_001_default_rules_findings():
    mt = _manifest_types()
    manifest = mt.manifest_from_dict(_manifest_dict())

    findings = model_linter.lint(manifest, None)
    findings = list(findings)

    got = sorted(
        (
            field(f, "rule"),
            field(f, "severity"),
            field(f, "node"),
            field(f, "column") if field(f, "column") is not None else "",
        )
        for f in findings
    )
    expected = sorted(
        [
            ("require-primary-key", "error", "entity.shop.orders", ""),
            ("require-description", "warn", "entity.shop.orders", ""),
            ("pii-classification", "warn", "entity.shop.orders", "email"),
        ]
    )
    assert got == expected

    by_rule = {field(f, "rule"): f for f in findings}
    assert field(by_rule["require-primary-key"], "column") is None
    assert field(by_rule["require-description"], "column") is None
    assert field(by_rule["pii-classification"], "column") == "email"

    assert "require-owner" not in [field(f, "rule") for f in findings]

    for f in findings:
        assert "orders" in field(f, "message")
    assert "email" in field(by_rule["pii-classification"], "message")