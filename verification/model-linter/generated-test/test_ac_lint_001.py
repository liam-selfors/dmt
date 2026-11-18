# hotdocs-criterion: sha256:f4ab720ea04909ac7e41e7e12f6b4f3475fe03371417b911d980af40036c314e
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
    gen = next(
        p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _column(name, type_text, description):
    return {
        "name": name,
        "type": type_text,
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
        },
    }


def test_ac_lint_001_default_rules_findings():
    manifest_types = _load_manifest_types()
    manifest = manifest_types.manifest_from_dict(_manifest_dict())

    findings = model_linter.lint(manifest, None)
    assert isinstance(findings, list)

    actual = sorted(
        (
            field(f, "rule"),
            field(f, "severity"),
            field(f, "node"),
            field(f, "column"),
        )
        for f in findings
    )
    expected = sorted(
        [
            ("require-primary-key", "error", "entity.shop.orders", None),
            ("require-description", "warn", "entity.shop.orders", None),
            ("pii-classification", "warn", "entity.shop.orders", "email"),
        ]
    )
    assert actual == expected

    assert not any(field(f, "rule") == "require-owner" for f in findings)

    for f in findings:
        message = field(f, "message")
        assert isinstance(message, str)
        assert "orders" in message
        if field(f, "rule") == "pii-classification":
            assert "email" in message