# hotdocs-criterion: sha256:8a4ddd82b4df2a826d20913b177f849d3dfd684e6382a70f73b386548cc6cdf5
import importlib.util
import sys
from pathlib import Path

import model_linter


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _col(name, type_, classification=None):
    return {
        "name": name, "type": type_, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": classification,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key, foreign_keys, description):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "core",
        "source_name": None, "description": description, "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys, "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


ORDER_ID = "entity.shop.Order"
CUSTOMER_ID = "entity.shop.customer"


def _build_manifest():
    mt = _manifest_types()
    order = _node(
        "Order",
        [
            _col("id", "bigint"),
            _col("select", "bigint"),
            _col("customer_id", "integer"),
            _col("phone_number", "string", "pii"),
            _col("home_address", "string"),
        ],
        {"name": "pk_order", "columns": ["id"], "enforcement": "auto"},
        [{
            "name": "fk_order_customer", "columns": ["customer_id"],
            "ref_unique_id": CUSTOMER_ID, "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False,
            "enforcement": "auto",
        }],
        "Customer orders",
    )
    customer = _node(
        "customer",
        [_col("id", "bigint")],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
        "Customers",
    )
    d = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0a1",
                     "generated_at": "2026-11-16T10:00:00Z",
                     "invocation_id": "00000000-0000-0000-0000-000000000000"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {ORDER_ID: order, CUSTOMER_ID: customer},
    }
    return mt.manifest_from_dict(d)


def _sev(value):
    v = getattr(value, "value", value)
    return str(v)


def _summ(findings):
    out = []
    for f in findings:
        out.append({
            "rule": field(f, "rule"),
            "severity": _sev(field(f, "severity")),
            "node": field(f, "node"),
            "column": field(f, "column"),
            "message": field(f, "message"),
        })
    return out


def _has(fs, rule, node, column):
    return any(f["rule"] == rule and f["node"] == node and f["column"] == column for f in fs)


def test_ac_lint_004_rule_conditions():
    manifest = _build_manifest()
    config = {"rules": {"require-owner": "error", "naming-convention": {"case": "snake"}}}
    fs = _summ(model_linter.lint(manifest, config))

    assert _has(fs, "naming-convention", ORDER_ID, None), fs
    assert _has(fs, "no-reserved-words", ORDER_ID, None), fs
    assert _has(fs, "no-reserved-words", ORDER_ID, "select"), fs
    assert _has(fs, "fk-type-match", ORDER_ID, "customer_id"), fs

    fk_index = [f for f in fs if f["rule"] == "fk-index" and f["node"] == ORDER_ID]
    assert fk_index, fs
    assert all(f["column"] is None for f in fk_index), fk_index
    assert any("fk_order_customer" in f["message"] for f in fk_index), fk_index

    assert _has(fs, "pii-classification", ORDER_ID, "home_address"), fs
    assert not _has(fs, "pii-classification", ORDER_ID, "phone_number"), fs

    owner = [f for f in fs if f["rule"] == "require-owner" and f["node"] == ORDER_ID]
    assert owner, fs
    assert all(f["severity"] == "error" for f in owner), owner
    assert all(f["column"] is None for f in owner), owner

    config2 = {"rules": {"fk-index": "off", "pii-classification": {"patterns": ["select"]}}}
    fs2 = _summ(model_linter.lint(_build_manifest(), config2))
    assert not any(f["rule"] == "fk-index" for f in fs2), fs2
    assert _has(fs2, "pii-classification", ORDER_ID, "select"), fs2