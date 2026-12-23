# hotdocs-criterion: sha256:0178d9daa5a28e690444af32fe5fd46ef3fa8e99bd0b4efb91674bea70f2d5c1
"""AC-REV-006: every file produced by to_model_files validates with model-schema."""

import importlib.util
import sys
from pathlib import Path

import pytest

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, module_name)


def _build_catalog(mt):
    customer_uid = "table.core.customer"
    orders_uid = "table.core.orders"

    customer = mt.Node(
        unique_id=customer_uid,
        resource_type="table",
        package=None,
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="customer_code", type="integer", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
        unique_keys=[
            mt.KeyConstraint(name="uq_customer_customer_code", columns=["customer_code"])
        ],
        original_file_path=None,
    )

    orders = mt.Node(
        unique_id=orders_uid,
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="integer", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id=customer_uid,
                referenced_columns=["customer_id"],
            )
        ],
        checks=[mt.Check(name="ck_orders_1", expression="amount >= 0")],
        indexes=[
            mt.Index(name="ix_orders_customer_id", columns=["customer_id"], unique=False)
        ],
        original_file_path=None,
    )

    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer_uid: customer, orders_uid: orders},
    )


def test_ac_rev_006_every_file_validates_with_model_schema():
    yaml = pytest.importorskip("yaml")
    mt = _load_dependency("manifest-types")
    ms = _load_dependency("model-schema")

    catalog = _build_catalog(mt)
    files = reverse_engineer.to_model_files(catalog)

    assert isinstance(files, dict)
    assert len(files) == 2
    for rel_path, text in files.items():
        data = yaml.safe_load(text)
        issues = ms.validate(data)
        rendered = [
            (field(i, "pointer"), field(i, "message")) for i in issues
        ]
        assert list(issues) == [], (rel_path, rendered)