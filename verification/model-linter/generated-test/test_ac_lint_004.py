# hotdocs-criterion: sha256:02a5bab8749195bf0d79841f355a12f8b491a379ffa41979577061b6eb821004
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
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


ORDER_UID = "entity.shop.Order"
CUSTOMER_UID = "source.shop.raw.customer"


def _col(mt, name, type_, classification=None):
    return mt.Column(
        name=name,
        type=type_,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=classification,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _build_manifest():
    mt = _manifest_types()
    order = mt.Node(
        unique_id=ORDER_UID,
        resource_type="entity",
        package="shop",
        name="Order",
        database=None,
        schema="core",
        source_name=None,
        description="Customer orders",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            _col(mt, "id", "bigint"),
            _col(mt, "select", "bigint"),
            _col(mt, "customer_id", "integer"),
            _col(mt, "phone_number", "string", classification="pii"),
            _col(mt, "home_address", "string"),
        ],
        primary_key=mt.KeyConstraint(name="pk_order", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_order_customer",
                columns=["customer_id"],
                ref_unique_id=CUSTOMER_UID,
                referenced_columns=["id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/order.yml",
    )
    customer = mt.Node(
        unique_id=CUSTOMER_UID,
        resource_type="source",
        package="shop",
        name="customer",
        database=None,
        schema="raw",
        source_name="raw",
        description="Customers",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[_col(mt, "id", "bigint")],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/sources.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={ORDER_UID: order, CUSTOMER_UID: customer},
    )


def _order_findings(findings):
    return [f for f in findings if field(f, "node") == ORDER_UID]


def _has(findings, rule, column="__any__"):
    out = []
    for f in findings:
        if field(f, "rule") != rule:
            continue
        if column != "__any__" and field(f, "column") != column:
            continue
        out.append(f)
    return out


def test_ac_lint_004_rule_conditions():
    manifest = _build_manifest()
    config = {"rules": {"require-owner": "error", "naming-convention": {"case": "snake"}}}
    findings = _order_findings(model_linter.lint(manifest, config))

    assert _has(findings, "naming-convention", None), findings
    assert _has(findings, "no-reserved-words", None), findings
    assert _has(findings, "no-reserved-words", "select"), findings
    assert _has(findings, "fk-type-match", "customer_id"), findings

    fk_index = _has(findings, "fk-index")
    assert fk_index, findings
    assert any(
        field(f, "column") is None and "fk_order_customer" in field(f, "message")
        for f in fk_index
    ), fk_index

    assert _has(findings, "pii-classification", "home_address"), findings
    assert not _has(findings, "pii-classification", "phone_number"), findings

    owner = _has(findings, "require-owner")
    assert owner, findings
    assert all(field(f, "severity") == "error" for f in owner), owner


def test_ac_lint_004_fk_index_off_and_custom_pii_patterns():
    manifest = _build_manifest()
    config = {"rules": {"fk-index": "off", "pii-classification": {"patterns": ["select"]}}}
    findings = _order_findings(model_linter.lint(manifest, config))

    assert not _has(findings, "fk-index"), findings
    assert _has(findings, "pii-classification", "select"), findings