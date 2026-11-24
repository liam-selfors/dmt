# hotdocs-criterion: sha256:910d877a5195509aca31f51f5648a8703c216fff50340282eaf9a1a353db1ff8
import dataclasses
import importlib.util
import sys
import types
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
    gen = next(
        (p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    if gen is None:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    try:
        return load_module(path, "manifest_types")
    except Exception:
        return None


def _with(value, **changes):
    if isinstance(value, dict):
        new = dict(value)
        new.update(changes)
        return new
    if dataclasses.is_dataclass(value):
        return dataclasses.replace(value, **changes)
    new = types.SimpleNamespace(**dict(vars(value)))
    for k, v in changes.items():
        setattr(new, k, v)
    return new


def _restricted_capabilities(base_caps):
    alter_add = field(base_caps, "alter_add")
    new_alter_add = _with(alter_add, foreign_key=False)
    return _with(
        base_caps,
        indexes=False,
        comments=False,
        rename_column=False,
        alter_add=new_alter_add,
    )


def _make_dialect():
    base_caps = dialect_core.BaseDialect().capabilities
    caps = _restricted_capabilities(base_caps)

    class RestrictedDialect(dialect_core.BaseDialect):
        pass

    dialect = RestrictedDialect()
    try:
        dialect.capabilities = caps
    except AttributeError:
        dialect = None

    if dialect is None or field(dialect.capabilities, "indexes") is not False:

        class RestrictedDialectProp(dialect_core.BaseDialect):
            @property
            def capabilities(self):
                return caps

            @capabilities.setter
            def capabilities(self, value):
                pass

        dialect = RestrictedDialectProp()
    return dialect


def _ns_node(**kw):
    defaults = dict(
        unique_id=None, resource_type="entity", package="shop", name=None,
        database=None, schema="core", source_name=None, description="",
        subject_area=None, tags=[], owner=None, meta={}, columns=[],
        primary_key=None, unique_keys=[], foreign_keys=[], checks=[],
        indexes=[], physical={}, grants=[], renamed_from=None,
        original_file_path=None,
    )
    defaults.update(kw)
    return types.SimpleNamespace(**defaults)


def _ns_column(**kw):
    defaults = dict(
        name=None, type=None, nullable=True, default=None, identity=False,
        description="", classification=None, tags=[], accepted_values=None,
        meta={}, renamed_from=None,
    )
    defaults.update(kw)
    return types.SimpleNamespace(**defaults)


def _build_fixture(mt):
    if mt is not None:
        Node, Column, KeyConstraint = mt.Node, mt.Column, mt.KeyConstraint
        ForeignKey, Index, Manifest = mt.ForeignKey, mt.Index, mt.Manifest
        metadata = mt.new_metadata()
    else:
        Node, Column = _ns_node, _ns_column
        KeyConstraint = ForeignKey = Index = Manifest = types.SimpleNamespace
        metadata = {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                    "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"}

    def key(name, columns):
        if mt is not None:
            return KeyConstraint(name=name, columns=columns)
        return KeyConstraint(name=name, columns=columns, enforcement="auto")

    customer = Node(
        unique_id="entity.shop.customer", resource_type="entity", package="shop",
        name="customer", database=None, schema="core", description="Customers",
        columns=[Column(name="customer_id", type="bigint", nullable=False,
                        description="Customer id")],
        primary_key=key("pk_customer", ["customer_id"]),
        original_file_path="models/customer.yml",
    )
    if mt is not None:
        fk = ForeignKey(name="fk_orders_customer", columns=["customer_id"],
                        ref_unique_id="entity.shop.customer",
                        referenced_columns=["customer_id"])
        index = Index(name="ix_orders_customer_id", columns=["customer_id"],
                      unique=False)
    else:
        fk = ForeignKey(name="fk_orders_customer", columns=["customer_id"],
                        ref_unique_id="entity.shop.customer",
                        referenced_columns=["customer_id"],
                        on_delete="no_action", on_update="no_action",
                        cardinality="many_to_one", optional=False,
                        enforcement="auto")
        index = Index(name="ix_orders_customer_id", columns=["customer_id"],
                      unique=False)
    orders = Node(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", database=None, schema="core", description="All orders",
        columns=[
            Column(name="order_id", type="bigint", nullable=False,
                   description="Order id"),
            Column(name="customer_id", type="bigint", nullable=False,
                   description="Customer"),
        ],
        primary_key=key("pk_orders", ["order_id"]),
        foreign_keys=[fk],
        indexes=[index],
        original_file_path="models/orders.yml",
    )
    manifest = Manifest(
        metadata=metadata, project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )
    return manifest, orders, index, fk


def test_unsupported_renderers_return_empty_or_raise():
    mt = _load_manifest_types()
    manifest, orders, index, fk = _build_fixture(mt)

    dialect = _make_dialect()
    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound

    caps = dialect.capabilities
    assert field(caps, "indexes") is False
    assert field(caps, "comments") is False
    assert field(caps, "rename_column") is False
    assert field(field(caps, "alter_add"), "foreign_key") is False

    assert list(dialect.create_index(orders, index)) == []
    assert list(dialect.comment_table(orders)) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "customer_id", "client_id")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")