# hotdocs-criterion: sha256:bd5b43bbf283327d2b74c7244f681d2dd889cab1bd500ca5f0e196c66949bab7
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


def _gen_dir():
    return next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _restricted_capabilities():
    base = dialect_core.BaseDialect().capabilities
    alter_add = dict(field(base, "alter_add"))
    alter_add["foreign_key"] = False
    if isinstance(base, dict):
        new = dict(base)
        new.update(
            indexes=False, comments=False, rename_column=False, alter_add=alter_add
        )
        return new
    return dataclasses.replace(
        base,
        indexes=False,
        comments=False,
        rename_column=False,
        alter_add=alter_add,
    )


def _make_dialect():
    restricted = _restricted_capabilities()

    class RestrictedDialect(dialect_core.BaseDialect):
        capabilities = restricted

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.capabilities = restricted
            except AttributeError:
                pass

    return RestrictedDialect()


def _node(mt, unique_id, name, columns, **extra):
    kwargs = dict(
        unique_id=unique_id,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )
    kwargs.update(extra)
    return mt.Node(**kwargs)


def _column(mt, name, type_="bigint", description=""):
    return mt.Column(
        name=name,
        type=type_,
        nullable=False,
        default=None,
        identity=False,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _setup():
    mt = _load_dep("manifest-types")
    customer = _node(
        mt,
        "entity.shop.customer",
        "customer",
        [_column(mt, "customer_id")],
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
        "entity.shop.orders",
        "orders",
        [_column(mt, "order_id", description="the order"), _column(mt, "customer_id")],
        description="All orders",
        foreign_keys=[fk],
        indexes=[index],
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )
    return manifest, orders, fk, index


def test_unsupported_renderers_return_empty_or_raise():
    manifest, orders, fk, index = _setup()
    dialect = _make_dialect()
    caps = dialect.capabilities
    assert field(caps, "indexes") is False
    assert field(caps, "comments") is False
    assert field(caps, "rename_column") is False
    assert field(caps, "alter_add")["foreign_key"] is False

    bound = dialect.bind(manifest)
    assert bound is dialect

    assert dialect.create_index(orders, index) == []
    assert dialect.comment_table(orders) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "order_id", "order_key")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")


def test_base_dialect_supports_same_operations():
    manifest, orders, fk, index = _setup()
    dialect = dialect_core.BaseDialect().bind(manifest)
    assert len(dialect.create_index(orders, index)) == 1
    assert len(dialect.comment_table(orders)) == 1
    assert len(dialect.rename_column(orders, "order_id", "order_key")) == 1
    assert len(dialect.add_constraint(orders, "foreign_key", fk, "native")) == 1