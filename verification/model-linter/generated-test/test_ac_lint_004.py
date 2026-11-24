# hotdocs-criterion: sha256:184ee04a182e16a2d1e7d77b6e04594fef086f5e19e1ec18d920e1330ca0e5d6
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


def _node(unique_id, resource_type, name, columns, source_name=None,
          description="", primary_key=None, foreign_keys=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": source_name,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/order.yml",
    }


ORDER_ID = "entity.shop.Order"
CUSTOMER_ID = "source.shop.raw.customer"


def _build_manifest():
    mt = _manifest_types()
    order = _node(
        ORDER_ID,
        "entity",
        "Order",
        [
            _column("id", "bigint"),
            _column("select", "bigint"),
            _column("customer_id", "integer"),
            _column("phone_number", "string", "pii"),
            _column("home_address", "string"),
        ],
        description="Customer orders",
        primary_key={"name": "pk_order", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[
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
    )
    customer = _node(
        CUSTOMER_ID,
        "source",
        "customer",
        [_column("id", "bigint")],
        source_name="raw",
        description="Customers",
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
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


def _order_findings(findings):
    return [f for f in findings if field(f, "node") == ORDER_ID]


def _has(findings, rule, column):
    return any(field(f, "rule") == rule and field(f, "column") == column for f in findings)


def test_ac_lint_004_rule_conditions():
    manifest = _build_manifest()
    config = {"rules": {"require-owner": "error", "naming-convention": {"case": "snake"}}}
    findings = _order_findings(list(model_linter.lint(manifest, config)))

    # naming-convention for the entity name "Order"
    assert _has(findings, "naming-convention", None), findings

    # no-reserved-words for entity Order and for column select
    assert _has(findings, "no-reserved-words", None), findings
    assert _has(findings, "no-reserved-words", "select"), findings

    # fk-type-match for customer_id (integer vs bigint)
    assert _has(findings, "fk-type-match", "customer_id"), findings

    # entity-level fk-index finding naming the foreign key
    fk_index = [f for f in findings if field(f, "rule") == "fk-index"]
    assert fk_index, findings
    assert any(
        field(f, "column") is None and "fk_order_customer" in field(f, "message")
        for f in fk_index
    ), fk_index

    # pii-classification for home_address but not phone_number
    assert _has(findings, "pii-classification", "home_address"), findings
    assert not _has(findings, "pii-classification", "phone_number"), findings

    # require-owner at error severity
    owner = [f for f in findings if field(f, "rule") == "require-owner"]
    assert owner, findings
    assert all(field(f, "severity") == "error" for f in owner), owner
    assert all(field(f, "column") is None for f in owner), owner


def test_ac_lint_004_overridden_options():
    manifest = _build_manifest()
    config = {"rules": {"fk-index": "off", "pii-classification": {"patterns": ["select"]}}}
    findings = _order_findings(list(model_linter.lint(manifest, config)))

    assert not any(field(f, "rule") == "fk-index" for f in findings), findings
    assert _has(findings, "pii-classification", "select"), findings