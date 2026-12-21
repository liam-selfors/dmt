# hotdocs-criterion: sha256:43d2200e0a1e04430665d21f7e60c6d670d734c02a7265ba74350830245e62a1
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _restricted_capabilities():
    base_caps = dialect_core.BaseDialect().capabilities
    alter_add = field(base_caps, "alter_add")
    if isinstance(alter_add, dict):
        new_alter_add = dict(alter_add)
        new_alter_add["foreign_key"] = False
    else:
        new_alter_add = dataclasses.replace(alter_add, foreign_key=False)
    return dataclasses.replace(
        base_caps,
        indexes=False,
        comments=False,
        rename_column=False,
        alter_add=new_alter_add,
    )


def _make_dialect():
    caps = _restricted_capabilities()

    class RestrictedDialect(dialect_core.BaseDialect):
        capabilities = caps

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.capabilities = caps
            except Exception:
                pass

    dialect = RestrictedDialect()
    assert field(dialect.capabilities, "indexes") is False
    assert field(dialect.capabilities, "comments") is False
    assert field(dialect.capabilities, "rename_column") is False
    assert field(field(dialect.capabilities, "alter_add"), "foreign_key") is False
    return dialect


def _build(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        description="Customers",
        columns=[
            mt.Column(name="customer_id", type="bigint", nullable=False, description="id"),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
        original_file_path="models/customer.yml",
    )
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["customer_id"],
    )
    index = mt.Index(name="ix_orders_customer_id", columns=["customer_id"], unique=False)
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="All orders",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False, description="order id"),
            mt.Column(name="customer_id", type="bigint", nullable=False, description="customer"),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"]),
        foreign_keys=[fk],
        indexes=[index],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return manifest, orders, fk, index


def test_ac_dcore_007_unsupported_renderers():
    mt = _load_manifest_types()
    manifest, orders, fk, index = _build(mt)
    dialect = _make_dialect()
    try:
        bound = dialect.bind(manifest)
        if bound is not None:
            dialect = bound
    except Exception:
        pass

    assert dialect.create_index(orders, index) == []
    assert dialect.comment_table(orders) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "customer_id", "cust_id")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")