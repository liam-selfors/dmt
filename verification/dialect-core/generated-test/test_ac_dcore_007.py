# hotdocs-criterion: sha256:5266162764fbf1fd4ec96aa6ae04b3cc0e0aa8d3c1ec0cf62527276a2b035fa0
"""AC-DCORE-007: unsupported renderers return [] or raise UnsupportedOperation.

Given a BaseDialect subclass whose capabilities set indexes false, comments
false, rename_column false and alter_add.foreign_key false
When create_index, comment_table, rename_column and add_constraint for a
foreign key are called
Then the first two return [] and the last two raise UnsupportedOperation
"""
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    existing_file = getattr(existing, "__file__", None) if existing else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), "manifest_types")


def _restricted_capabilities():
    base = dialect_core.BaseDialect().capabilities
    alter_add = dict(base.alter_add)
    alter_add["foreign_key"] = False
    return dataclasses.replace(
        base,
        indexes=False,
        comments=False,
        rename_column=False,
        alter_add=alter_add,
    )


def _restricted_dialect():
    caps = _restricted_capabilities()

    class RestrictedDialect(dialect_core.BaseDialect):
        capabilities = caps

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.capabilities = caps

    return RestrictedDialect()


def _model():
    mt = _manifest_types()
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        description="Customers",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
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
        foreign_keys=[fk],
        indexes=[index],
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return manifest, orders, index, fk


def test_capabilities_are_as_given():
    dialect = _restricted_dialect()
    caps = dialect.capabilities
    assert caps.indexes is False
    assert caps.comments is False
    assert caps.rename_column is False
    assert caps.alter_add["foreign_key"] is False


def test_create_index_returns_empty_list_when_indexes_false():
    manifest, orders, index, _fk = _model()
    dialect = _restricted_dialect()
    dialect.bind(manifest)
    assert dialect.create_index(orders, index) == []


def test_comment_table_returns_empty_list_when_comments_false():
    manifest, orders, _index, _fk = _model()
    dialect = _restricted_dialect()
    dialect.bind(manifest)
    assert dialect.comment_table(orders) == []


def test_rename_column_raises_when_rename_column_false():
    manifest, orders, _index, _fk = _model()
    dialect = _restricted_dialect()
    dialect.bind(manifest)
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "customer_id", "cust_id")


def test_add_foreign_key_constraint_raises_when_alter_add_false():
    manifest, orders, _index, fk = _model()
    dialect = _restricted_dialect()
    dialect.bind(manifest)
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")


def test_supported_base_dialect_renders_the_same_calls():
    # Control: with the base capabilities the same calls produce SQL, so the
    # empty lists and errors above are caused by the capabilities.
    manifest, orders, index, fk = _model()
    dialect = dialect_core.BaseDialect()
    dialect.bind(manifest)
    assert len(dialect.create_index(orders, index)) == 1
    assert len(dialect.comment_table(orders)) == 1
    assert len(dialect.rename_column(orders, "customer_id", "cust_id")) == 1
    assert len(dialect.add_constraint(orders, "foreign_key", fk, "native")) == 1