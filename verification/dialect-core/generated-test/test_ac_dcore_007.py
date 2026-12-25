# hotdocs-criterion: sha256:9c69097438b7af3f28e853d1dbdc9c4168cdbb739d1f8384f37cf88e31bd13a5
"""AC-DCORE-007: unsupported renderers return [] or raise UnsupportedOperation.

Given a BaseDialect subclass whose capabilities set indexes false, comments
false, rename_column false and alter_add.foreign_key false
When create_index, comment_table, rename_column and add_constraint for a
foreign key are called
Then the first two return [] and the last two raise UnsupportedOperation
"""

import copy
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _set(value, name, new):
    if isinstance(value, dict):
        value[name] = new
    else:
        object.__setattr__(value, name, new)


def _manifest_types():
    here = Path(dialect_core.__file__).resolve()
    gen = None
    for p in here.parents:
        if p.name == "gen":
            gen = p
            break
    if gen is None:
        gen = here.parent.parent
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _base_capabilities():
    return dialect_core.BaseDialect().capabilities


def _no_caps():
    caps = copy.deepcopy(_base_capabilities())
    alter_add = dict(field(caps, "alter_add"))
    alter_add["foreign_key"] = False
    _set(caps, "indexes", False)
    _set(caps, "comments", False)
    _set(caps, "rename_column", False)
    _set(caps, "alter_add", alter_add)
    _set(caps, "dialect", "nocaps")
    return caps


def _make_dialect():
    caps = _no_caps()

    class NoCapsDialect(dialect_core.BaseDialect):
        name = "nocaps"
        capabilities = caps

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.capabilities = caps
            except AttributeError:
                pass

    return NoCapsDialect()


def _fixture():
    mt = _manifest_types()
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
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
        enforcement="native",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        description="All orders",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False,
                      description="Order id"),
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
    dialect = _make_dialect()
    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound
    return dialect, orders, fk


def test_dialect_reports_disabled_capabilities():
    dialect, _, _ = _fixture()
    caps = dialect.capabilities
    assert field(caps, "indexes") is False
    assert field(caps, "comments") is False
    assert field(caps, "rename_column") is False
    assert field(caps, "alter_add")["foreign_key"] is False


def test_create_index_returns_empty_list_when_indexes_false():
    dialect, orders, _ = _fixture()
    index = field(orders, "indexes")[0]
    assert dialect.create_index(orders, index) == []


def test_comment_table_returns_empty_list_when_comments_false():
    dialect, orders, _ = _fixture()
    assert dialect.comment_table(orders) == []


def test_rename_column_raises_when_rename_column_false():
    dialect, orders, _ = _fixture()
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "order_id", "id")


def test_add_foreign_key_raises_when_alter_add_foreign_key_false():
    dialect, orders, fk = _fixture()
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")