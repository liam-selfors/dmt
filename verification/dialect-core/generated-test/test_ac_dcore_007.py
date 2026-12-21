# hotdocs-criterion: sha256:37fa14c10f1e47efd0c5aa71d0a4f165d3f234c7ddb4d3f0a0851c9c446e517d
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types(dialect_core):
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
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


def _restricted_capabilities(base_caps):
    alter_add = dict(field(base_caps, "alter_add"))
    alter_add["foreign_key"] = False
    changes = {
        "indexes": False,
        "comments": False,
        "rename_column": False,
        "alter_add": alter_add,
    }
    if isinstance(base_caps, dict):
        new_caps = dict(base_caps)
        new_caps.update(changes)
        return new_caps
    return dataclasses.replace(base_caps, **changes)


def _make_dialect(dialect_core):
    restricted = _restricted_capabilities(dialect_core.BaseDialect().capabilities)

    class RestrictedDialect(dialect_core.BaseDialect):
        capabilities = restricted

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.capabilities = restricted
            except AttributeError:
                pass

    return RestrictedDialect()


def _build(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        description="Customers",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
        original_file_path="models/customer.yml",
    )
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["customer_id"],
    )
    index = mt.Index(name="ix_orders_customer_id", columns=["customer_id"])
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Orders placed by customers",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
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
    import dialect_core

    mt = _manifest_types(dialect_core)
    manifest, orders, fk, index = _build(mt)

    dialect = _make_dialect(dialect_core)
    caps = dialect.capabilities
    assert field(caps, "indexes") is False
    assert field(caps, "comments") is False
    assert field(caps, "rename_column") is False
    assert field(caps, "alter_add")["foreign_key"] is False

    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound

    assert dialect.create_index(orders, index) == []
    assert dialect.comment_table(orders) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "customer_id", "cust_id")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")