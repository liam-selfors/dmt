# hotdocs-criterion: sha256:0cf5e14d8c3e51ba7996422f51ac021ba6424802225498df88d82eff2b821cac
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
    return load_module(str(path), "manifest_types")


def _column(name, type_text, classification=None, nullable=True):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": classification,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, name, columns, primary_key, foreign_keys, description, owner):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": owner,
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
CUSTOMER_ID = "entity.shop.customer"


def _build_manifest():
    mt = _load_manifest_types()
    order = _node(
        ORDER_ID,
        "Order",
        [
            _column("id", "bigint", nullable=False),
            _column("select", "bigint"),
            _column("customer_id", "integer"),
            _column("phone_number", "string", classification="pii"),
            _column("home_address", "string"),
        ],
        {"name": "pk_order", "columns": ["id"], "enforcement": "auto"},
        [
            {
                "name": "fk_order_customer",
                "columns": ["customer_id"],
                "ref_unique_id": CUSTOMER_ID,
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        "Customer orders",
        None,
    )
    customer = _node(
        CUSTOMER_ID,
        "customer",
        [_column("id", "bigint", nullable=False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
        "Customers",
        "data-team",
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {ORDER_ID: order, CUSTOMER_ID: customer},
    }
    return mt.manifest_from_dict(d)


def _has(findings, rule, node=None, column="__any__", severity=None):
    for f in findings:
        if field(f, "rule") != rule:
            continue
        if node is not None and field(f, "node") != node:
            continue
        if column != "__any__" and field(f, "column") != column:
            continue
        if severity is not None and field(f, "severity") != severity:
            continue
        return True
    return False


def test_ac_lint_004_rule_conditions():
    manifest = _build_manifest()
    config = {"rules": {"require-owner": "error", "naming-convention": {"case": "snake"}}}
    findings = model_linter.lint(manifest, config)

    # naming-convention for entity Order (entity-level)
    assert _has(findings, "naming-convention", ORDER_ID, None)

    # no-reserved-words for entity Order and column select
    assert _has(findings, "no-reserved-words", ORDER_ID, None)
    assert _has(findings, "no-reserved-words", ORDER_ID, "select")

    # fk-type-match for customer_id
    assert _has(findings, "fk-type-match", ORDER_ID, "customer_id")

    # entity-level fk-index naming fk_order_customer
    fk_index = [
        f for f in findings
        if field(f, "rule") == "fk-index" and field(f, "node") == ORDER_ID
    ]
    assert fk_index
    assert any(
        field(f, "column") is None and "fk_order_customer" in field(f, "message")
        for f in fk_index
    )

    # pii-classification for home_address, not phone_number
    assert _has(findings, "pii-classification", ORDER_ID, "home_address")
    assert not _has(findings, "pii-classification", ORDER_ID, "phone_number")

    # require-owner at error severity
    assert _has(findings, "require-owner", ORDER_ID, None, severity="error")

    # Second configuration
    config2 = {"rules": {"fk-index": "off", "pii-classification": {"patterns": ["select"]}}}
    findings2 = model_linter.lint(_build_manifest(), config2)
    assert not any(field(f, "rule") == "fk-index" for f in findings2)
    assert _has(findings2, "pii-classification", ORDER_ID, "select")