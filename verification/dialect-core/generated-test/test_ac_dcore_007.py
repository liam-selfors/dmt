# hotdocs-criterion: sha256:be945d7d7adcf4b25e57d815a2634ca2bfda0348427c4c812b28b6357a9f320f
import dataclasses
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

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
    try:
        gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    except StopIteration:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return None
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _build_objects():
    mt = _load_manifest_types()
    if mt is not None:
        Column = mt.Column
        KeyConstraint = mt.KeyConstraint
        ForeignKey = mt.ForeignKey
        Index = mt.Index
        Node = mt.Node
        Manifest = mt.Manifest
        metadata = mt.new_metadata()
    else:
        Column = KeyConstraint = ForeignKey = Index = Node = Manifest = SimpleNamespace
        metadata = {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "x",
        }

    def col(name, type_, nullable=True, description=""):
        kwargs = dict(
            name=name, type=type_, nullable=nullable, default=None,
            identity=False, description=description, classification=None,
            tags=[], accepted_values=None, meta={}, renamed_from=None,
        )
        if Column is SimpleNamespace:
            kwargs.update(default_sql=False, default_printed=None)
        return Column(**kwargs)

    def node(unique_id, name, columns, pk, fks, indexes, description):
        kwargs = dict(
            unique_id=unique_id, resource_type="entity", package="shop",
            name=name, database=None, schema="core", source_name=None,
            description=description, subject_area=None, tags=[], owner=None,
            meta={}, columns=columns, primary_key=pk, unique_keys=[],
            foreign_keys=fks, checks=[], indexes=indexes, physical={},
            grants=[], renamed_from=None,
            original_file_path="models/" + name + ".yml",
        )
        return Node(**kwargs)

    customer = node(
        "entity.shop.customer", "customer",
        [col("customer_id", "bigint", nullable=False)],
        KeyConstraint(name="pk_customer", columns=["customer_id"], enforcement="auto"),
        [], [], "Customers",
    )
    fk = ForeignKey(
        name="fk_orders_customer", columns=["customer_id"],
        ref_unique_id="entity.shop.customer", referenced_columns=["customer_id"],
        on_delete="no_action", on_update="no_action",
        cardinality="many_to_one", optional=False, enforcement="auto",
    )
    if Index is SimpleNamespace:
        index = Index(name="ix_orders_customer_id", columns=["customer_id"], unique=False, postgres=None)
    else:
        index = Index(name="ix_orders_customer_id", columns=["customer_id"], unique=False)
    orders = node(
        "entity.shop.orders", "orders",
        [
            col("order_id", "bigint", nullable=False),
            col("customer_id", "bigint", nullable=False),
            col("amount", "decimal(18,2)", description="Order amount"),
        ],
        KeyConstraint(name="pk_orders", columns=["order_id"], enforcement="auto"),
        [fk], [index], "All orders",
    )
    manifest_kwargs = dict(
        metadata=metadata, project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )
    manifest = Manifest(**manifest_kwargs)
    return orders, fk, index, manifest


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
            except AttributeError:
                pass

    d = RestrictedDialect()
    assert field(d.capabilities, "indexes") is False
    assert field(d.capabilities, "comments") is False
    assert field(d.capabilities, "rename_column") is False
    assert field(field(d.capabilities, "alter_add"), "foreign_key") is False
    return d


def test_ac_dcore_007_unsupported_renderers():
    orders, fk, index, manifest = _build_objects()
    dialect = _make_dialect()
    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound

    assert list(dialect.create_index(orders, index)) == []
    assert list(dialect.comment_table(orders)) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "amount", "total")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")