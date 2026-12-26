# hotdocs-criterion: sha256:29ac0876d852ebc2a33faadb48891e0424992162facdd0a363b25ca4c3578bff
import copy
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


def _set(container, name, value):
    if isinstance(container, dict):
        container[name] = value
    else:
        setattr(container, name, value)


def _restricted_capabilities():
    caps = copy.deepcopy(dialect_core.BaseDialect().capabilities)
    _set(caps, "indexes", False)
    _set(caps, "comments", False)
    _set(caps, "rename_column", False)
    alter_add = field(caps, "alter_add")
    _set(alter_add, "foreign_key", False)
    return caps


def _make_dialect():
    caps = _restricted_capabilities()

    class RestrictedDialect(dialect_core.BaseDialect):
        capabilities = caps

    d = RestrictedDialect()
    try:
        d.capabilities = caps
    except AttributeError:
        pass
    return d


def _fixture():
    mt = _load_manifest_types()
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        description="",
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
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        description="All the orders",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"]),
        foreign_keys=[fk],
        indexes=[mt.Index(name="ix_orders_customer_id", columns=["customer_id"])],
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
    return manifest, orders, fk


def test_base_dialect_renders_index_and_comment_when_supported():
    manifest, orders, _fk = _fixture()
    d = dialect_core.BaseDialect().bind(manifest)
    assert d.create_index(orders, orders.indexes[0]) != []
    assert d.comment_table(orders) != []


def test_unsupported_renderers_return_empty_or_raise():
    manifest, orders, fk = _fixture()
    d = _make_dialect()
    bound = d.bind(manifest)
    if bound is not None:
        d = bound

    assert d.create_index(orders, orders.indexes[0]) == []
    assert d.comment_table(orders) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        d.rename_column(orders, "customer_id", "client_id")

    with pytest.raises(dialect_core.UnsupportedOperation):
        d.add_constraint(orders, "foreign_key", fk, "native")