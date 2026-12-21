# hotdocs-criterion: sha256:ebac1f9162bd3eb37925d6ee62dfe39cf656f63c9875299ee1d1a0ba5ffcf9f7
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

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


def _build_manifest():
    mt = _manifest_types()
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        description="Customers of the shop",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Orders placed by customers",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="number", type="string", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        unique_keys=[mt.KeyConstraint(name="uq_orders_number", columns=["number"])],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
        checks=[mt.Check(name="ck_orders_1", expression="id >= 0")],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )


def _fixtures():
    return [
        SimpleNamespace(constraint="FK_ORDERS_CUSTOMER"),
        SimpleNamespace(constraint=None),
        SimpleNamespace(constraint="ck_orders_1"),
    ]


def _require_fixture(findings):
    return [
        (
            field(f, "severity"),
            field(f, "node"),
            field(f, "column"),
            field(f, "message"),
        )
        for f in findings
        if field(f, "rule") == "require-fixture"
    ]


def test_ac_lint_006_require_fixture():
    manifest = _build_manifest()
    fixtures = _fixtures()

    # Default config: require-fixture is off.
    findings = model_linter.lint(manifest, None, fixtures)
    assert _require_fixture(findings) == []

    # Warn: only uncovered constraints, in order.
    findings = model_linter.lint(
        manifest, {"rules": {"require-fixture": "warn"}}, fixtures
    )
    assert _require_fixture(findings) == [
        (
            "warn",
            "entity.shop.customer",
            None,
            "constraint pk_customer of entity customer has no fixture",
        ),
        (
            "warn",
            "entity.shop.orders",
            None,
            "constraint pk_orders of entity orders has no fixture",
        ),
        (
            "warn",
            "entity.shop.orders",
            None,
            "constraint uq_orders_number of entity orders has no fixture",
        ),
    ]

    # Error with no fixtures: every constraint of orders, in order.
    findings = model_linter.lint(
        manifest, {"rules": {"require-fixture": "error"}}, None
    )
    orders_findings = [
        f for f in _require_fixture(findings) if f[1] == "entity.shop.orders"
    ]
    assert orders_findings == [
        (
            "error",
            "entity.shop.orders",
            None,
            "constraint " + name + " of entity orders has no fixture",
        )
        for name in ["pk_orders", "uq_orders_number", "fk_orders_customer", "ck_orders_1"]
    ]

    # rules() ends with require-owner and require-fixture, both off.
    rules = [tuple(r) for r in model_linter.rules()]
    assert rules[-2:] == [("require-owner", "off"), ("require-fixture", "off")]