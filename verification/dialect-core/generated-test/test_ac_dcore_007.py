# hotdocs-criterion: sha256:a081963d29d1871a997d81af9ac0f1b34e9a55a408f420cddac774cf59f92eff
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, "manifest_types")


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

    d = RestrictedDialect()
    if d.capabilities is not caps:
        try:
            d.capabilities = caps
        except AttributeError:
            pass
    assert field(d.capabilities, "indexes") is False
    assert field(d.capabilities, "comments") is False
    assert field(d.capabilities, "rename_column") is False
    assert field(field(d.capabilities, "alter_add"), "foreign_key") is False
    return d


def _column(mt, name, type_text, nullable=True):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=nullable,
        default=None,
        identity=False,
        description="A column",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _node(mt, name, columns, primary_key=None, foreign_keys=None, indexes=None):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="The " + name + " table",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=foreign_keys or [],
        checks=[],
        indexes=indexes or [],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def test_ac_dcore_007_unsupported_renderers():
    mt = _load_manifest_types()

    customer = _node(
        mt,
        "customer",
        [_column(mt, "customer_id", "bigint", nullable=False)],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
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
    index = mt.Index(name="ix_orders_customer_id", columns=["customer_id"], unique=False)
    orders = _node(
        mt,
        "orders",
        [
            _column(mt, "order_id", "bigint", nullable=False),
            _column(mt, "customer_id", "bigint", nullable=False),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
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

    d = _make_dialect()
    bound = d.bind(manifest)
    if bound is not None:
        d = bound

    assert d.create_index(orders, index) == []
    assert d.comment_table(orders) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        d.rename_column(orders, "customer_id", "client_id")

    with pytest.raises(dialect_core.UnsupportedOperation):
        d.add_constraint(orders, "foreign_key", fk, "native")