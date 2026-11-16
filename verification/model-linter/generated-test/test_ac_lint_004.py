import importlib.util
import os
import sys
from dataclasses import dataclass, field as dc_field
from typing import Any, Optional

import model_linter


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
    root = _tool_root()
    if root is None:
        return None
    base = os.path.join(root, "gen", "manifest-types")
    for path in (os.path.join(base, "manifest_types.py"),
                 os.path.join(base, "manifest_types", "__init__.py")):
        if os.path.isfile(path):
            name = "manifest_types"
            if name in sys.modules:
                return sys.modules[name]
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            return module
    return None


# Fallback local types mirroring the documented manifest-types shapes.
@dataclass
class _Column:
    name: str
    type: str
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclass
class _ForeignKey:
    name: str
    columns: list
    ref_unique_id: str
    referenced_columns: list
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass
class _KeyConstraint:
    name: str
    columns: list
    enforcement: str = "auto"


@dataclass
class _Node:
    unique_id: str
    resource_type: str
    package: str
    name: str
    database: Any = None
    schema: Any = "core"
    source_name: Any = None
    description: str = ""
    subject_area: Any = None
    tags: list = dc_field(default_factory=list)
    owner: Any = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Any = None
    original_file_path: Any = None


@dataclass
class _Manifest:
    metadata: dict
    project_name: Any
    target_name: Any
    adapter_type: Any
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)


def _types():
    mt = _load_manifest_types()
    if mt is not None and all(hasattr(mt, n) for n in
                              ("Column", "ForeignKey", "KeyConstraint", "Node", "Manifest")):
        meta = mt.new_metadata() if hasattr(mt, "new_metadata") else {}
        return mt.Column, mt.ForeignKey, mt.KeyConstraint, mt.Node, mt.Manifest, meta
    meta = {"dmt_schema_version": 1, "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"}
    return _Column, _ForeignKey, _KeyConstraint, _Node, _Manifest, meta


ORDER_ID = "entity.shop.Order"
CUSTOMER_ID = "entity.shop.customer"


def _col(Column, name, type_, classification=None):
    return Column(name=name, type=type_, nullable=True, default=None, identity=False,
                  description="", classification=classification, tags=[],
                  accepted_values=None, meta={}, renamed_from=None)


def _node(Node, uid, name, columns, pk, fks, description, owner):
    return Node(unique_id=uid, resource_type="entity", package="shop", name=name,
                database=None, schema="core", source_name=None,
                description=description, subject_area=None, tags=[], owner=owner,
                meta={}, columns=columns, primary_key=pk, unique_keys=[],
                foreign_keys=fks, checks=[], indexes=[], physical={}, grants=[],
                renamed_from=None, original_file_path="models/x.yml")


def _manifest():
    Column, ForeignKey, KeyConstraint, Node, Manifest, meta = _types()
    customer = _node(
        Node, CUSTOMER_ID, "customer",
        [_col(Column, "id", "bigint")],
        KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto"),
        [], "Customers", "team",
    )
    order = _node(
        Node, ORDER_ID, "Order",
        [
            _col(Column, "id", "bigint"),
            _col(Column, "select", "bigint"),
            _col(Column, "customer_id", "integer"),
            _col(Column, "phone_number", "string", "pii"),
            _col(Column, "home_address", "string"),
        ],
        KeyConstraint(name="pk_order", columns=["id"], enforcement="auto"),
        [ForeignKey(name="fk_order_customer", columns=["customer_id"],
                    ref_unique_id=CUSTOMER_ID, referenced_columns=["id"],
                    on_delete="no_action", on_update="no_action",
                    cardinality="many_to_one", optional=False, enforcement="auto")],
        "Orders placed", None,
    )
    return Manifest(metadata=meta, project_name="shop", target_name="dev",
                    adapter_type="duckdb",
                    defaults={"enforcement": "auto", "strict_constraints": False},
                    nodes={ORDER_ID: order, CUSTOMER_ID: customer})


def _order_findings(findings):
    return [f for f in findings if field(f, "node") == ORDER_ID]


def _has(findings, rule, column="__any__"):
    for f in findings:
        if field(f, "rule") != rule:
            continue
        if column == "__any__" or field(f, "column") == column:
            return True
    return False


def test_ac_lint_004_rule_conditions():
    findings = model_linter.lint(
        _manifest(),
        {"rules": {"require-owner": "error", "naming-convention": {"case": "snake"}}},
    )
    of = _order_findings(findings)

    assert _has(of, "naming-convention", None), of
    assert _has(of, "no-reserved-words", None), of
    assert _has(of, "no-reserved-words", "select"), of
    assert _has(of, "fk-type-match", "customer_id"), of

    fk_index = [f for f in of if field(f, "rule") == "fk-index"]
    assert fk_index, of
    assert any(field(f, "column") is None and "fk_order_customer" in field(f, "message")
               for f in fk_index), fk_index

    assert _has(of, "pii-classification", "home_address"), of
    assert not _has(of, "pii-classification", "phone_number"), of

    owner = [f for f in of if field(f, "rule") == "require-owner"]
    assert owner, of
    assert all(field(f, "severity") == "error" for f in owner), owner

    findings2 = model_linter.lint(
        _manifest(),
        {"rules": {"fk-index": "off", "pii-classification": {"patterns": ["select"]}}},
    )
    of2 = _order_findings(findings2)
    assert not any(field(f, "rule") == "fk-index" for f in findings2), findings2
    assert _has(of2, "pii-classification", "select"), of2