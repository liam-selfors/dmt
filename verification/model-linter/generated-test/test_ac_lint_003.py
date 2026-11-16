import importlib.util
import os
import sys
import types

import pytest

import model_linter


def _tool_root():
    here = os.path.dirname(os.path.abspath(model_linter.__file__))
    cur = here
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _load_manifest_types():
    roots = []
    tr = _tool_root()
    if tr:
        roots.append(tr)
    roots.append(os.getcwd())
    for root in roots:
        for path in (
            os.path.join(root, "gen", "manifest-types", "manifest_types.py"),
            os.path.join(root, "gen", "manifest-types", "manifest_types", "__init__.py"),
        ):
            if os.path.isfile(path):
                name = "manifest_types"
                spec = importlib.util.spec_from_file_location(name, path)
                module = importlib.util.module_from_spec(spec)
                sys.modules[name] = module
                spec.loader.exec_module(module)
                return module
    return None


def _node_dict():
    return {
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
                "description": "Order identifier",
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
        "nodes": {"entity.shop.orders": _node_dict()},
    }


def _make_manifest():
    mt = _load_manifest_types()
    if mt is not None:
        return mt.manifest_from_dict(_manifest_dict())
    # Fallback: attribute-shaped stand-in following the documented Manifest shape.
    d = _manifest_dict()
    nd = d["nodes"]["entity.shop.orders"]
    col = types.SimpleNamespace(**nd["columns"][0])
    pk = types.SimpleNamespace(**nd["primary_key"])
    node_fields = dict(nd)
    node_fields["columns"] = [col]
    node_fields["primary_key"] = pk
    node = types.SimpleNamespace(**node_fields)
    mfields = dict(d)
    mfields["nodes"] = {"entity.shop.orders": node}
    return types.SimpleNamespace(**mfields)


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


@pytest.mark.parametrize("config", BAD_CONFIGS, ids=[repr(c) for c in BAD_CONFIGS])
def test_invalid_config_raises_lint_config_error(config):
    manifest = _make_manifest()
    with pytest.raises(model_linter.LintConfigError) as excinfo:
        model_linter.lint(manifest, config)
    assert str(excinfo.value).strip() != ""