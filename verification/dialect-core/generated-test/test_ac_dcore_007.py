# hotdocs-criterion: sha256:4faab2ab4abd9b2a123be2067d0ae89b4f9541f71a3983d1a0bcb38e4b51c0b9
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(slug):
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _manifest_types():
    path, module_name = _dependency_path("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _build_manifest(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        description="Customers",
        columns=[
            mt.Column(name="customer_id", type="bigint", nullable=False,
                      description="Customer key"),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"],
                                     enforcement="auto"),
        original_file_path="models/customer.yml",
    )
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["customer_id"],
        on_delete="no_action",
        on_update="no_action",
        cardinality="many_to_one",
        optional=False,
        enforcement="auto",
    )
    index = mt.Index(name="ix_orders_customer_id", columns=["customer_id"],
                     unique=False)
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        description="All orders placed",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False,
                      description="Order key"),
            mt.Column(name="customer_id", type="bigint", nullable=False,
                      description="Ordering customer"),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"],
                                     enforcement="auto"),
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


def _restricted_capabilities():
    base_caps = dialect_core.BaseDialect().capabilities
    alter_add = dict(field(base_caps, "alter_add"))
    alter_add["foreign_key"] = False
    return dataclasses.replace(
        base_caps,
        indexes=False,
        comments=False,
        rename_column=False,
        alter_add=alter_add,
    )


def _make_restricted_dialect():
    caps = _restricted_capabilities()

    class RestrictedDialect(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return caps

        @capabilities.setter
        def capabilities(self, value):
            # Ignore any assignment the base constructor makes.
            pass

    return RestrictedDialect()


def test_ac_dcore_007_unsupported_renderers():
    mt = _manifest_types()
    manifest, orders, fk, index = _build_manifest(mt)

    dialect = _make_restricted_dialect()
    dialect.bind(manifest)

    caps = dialect.capabilities
    assert field(caps, "indexes") is False
    assert field(caps, "comments") is False
    assert field(caps, "rename_column") is False
    assert field(caps, "alter_add")["foreign_key"] is False

    # Positive control: the unrestricted base dialect renders these.
    base = dialect_core.BaseDialect().bind(manifest)
    assert base.create_index(orders, index) != []
    assert base.comment_table(orders) != []

    # Then: the first two return [].
    assert dialect.create_index(orders, index) == []
    assert dialect.comment_table(orders) == []

    # Then: the last two raise UnsupportedOperation.
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "customer_id", "client_id")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")