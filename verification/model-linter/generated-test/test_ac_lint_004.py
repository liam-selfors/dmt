# hotdocs-criterion: sha256:3c394bc9d45b21550f4a29de8f3938c6bd7972a0da1013be10b3442e9661b5df
"""AC-LINT-004: rule finding conditions, reserved words and default PII patterns."""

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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_text, classification=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": classification,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, description, columns, primary_key, foreign_keys):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


ORDER_ID = "entity.shop.Order"


def _build_manifest():
    mt = _manifest_types()
    customer = _node(
        "customer",
        "Customers",
        [_column("id", "bigint")],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    order = _node(
        "Order",
        "Orders placed by customers",
        [
            _column("id", "bigint"),
            _column("select", "bigint"),
            _column("customer_id", "integer"),
            _column("phone_number", "string", "pii"),
            _column("home_address", "string"),
        ],
        {"name": "pk_order", "columns": ["id"], "enforcement": "auto"},
        [
            {
                "name": "fk_order_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            ORDER_ID: order,
        },
    }
    return mt.manifest_from_dict(d)


def _order_findings(findings):
    return [f for f in findings if field(f, "node") == ORDER_ID]


def _has(findings, rule, column):
    return any(
        field(f, "rule") == rule and field(f, "column") == column for f in findings
    )


def test_ac_lint_004_rule_conditions():
    manifest = _build_manifest()
    config = {"rules": {"require-owner": "error", "naming-convention": {"case": "snake"}}}
    findings = _order_findings(list(model_linter.lint(manifest, config)))

    # naming-convention for entity Order
    assert _has(findings, "naming-convention", None), findings

    # no-reserved-words for entity Order and column select
    assert _has(findings, "no-reserved-words", None), findings
    assert _has(findings, "no-reserved-words", "select"), findings

    # fk-type-match for customer_id
    assert _has(findings, "fk-type-match", "customer_id"), findings

    # entity-level fk-index naming fk_order_customer
    fk_index = [f for f in findings if field(f, "rule") == "fk-index"]
    assert fk_index, findings
    assert any(
        field(f, "column") is None and "fk_order_customer" in field(f, "message")
        for f in fk_index
    ), fk_index

    # pii-classification for home_address but not phone_number
    assert _has(findings, "pii-classification", "home_address"), findings
    assert not _has(findings, "pii-classification", "phone_number"), findings

    # require-owner at error
    owner = [f for f in findings if field(f, "rule") == "require-owner"]
    assert owner, findings
    assert all(field(f, "severity") == "error" for f in owner), owner
    assert all(field(f, "column") is None for f in owner), owner


def test_ac_lint_004_fk_index_off_and_custom_pii_patterns():
    manifest = _build_manifest()
    config = {"rules": {"fk-index": "off", "pii-classification": {"patterns": ["select"]}}}
    findings = _order_findings(list(model_linter.lint(manifest, config)))

    assert not any(field(f, "rule") == "fk-index" for f in findings), findings
    assert _has(findings, "pii-classification", "select"), findings