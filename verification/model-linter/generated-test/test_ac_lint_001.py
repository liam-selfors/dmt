import importlib.util
import os
import sys

import model_linter


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    path = os.path.abspath(model_linter.__file__)
    cur = os.path.dirname(path)
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _load_manifest_types():
    root = _tool_root()
    if root is None:
        return None
    base = os.path.join(root, "gen", "manifest-types")
    candidates = [
        os.path.join(base, "manifest_types.py"),
        os.path.join(base, "manifest_types", "__init__.py"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            name = "manifest_types"
            if name in sys.modules and getattr(sys.modules[name], "__file__", None) == path:
                return sys.modules[name]
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            return module
    return None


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


def _build_manifest():
    d = _manifest_dict()
    mt = _load_manifest_types()
    if mt is not None and hasattr(mt, "manifest_from_dict"):
        return mt.manifest_from_dict(d)
    return d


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

    # nothing for require-owner (default off)
    assert not any(field(f, "rule") == "require-owner" for f in findings)

    # messages name the entity (and the column for column-level findings)
    for f in findings:
        msg = field(f, "message")
        assert isinstance(msg, str)
        assert "orders" in msg
        if field(f, "column") is not None:
            assert field(f, "column") in msg