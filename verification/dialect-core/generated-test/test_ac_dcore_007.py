# hotdocs-criterion: sha256:c7b4caa627a56b751b2797f03f1ba64b7c618bfcd44b52394d2869d01d3c45dd
import dataclasses
import importlib.util
import os
import sys
import types
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Optional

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


# Fallback stand-ins with the documented manifest-types field shapes, used
# only when the real manifest-types module cannot be found.


@dataclass
class _Column:
    name: str = None
    type: str = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Any = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Any = None


@dataclass
class _KeyConstraint:
    name: str = None
    columns: list = dc_field(default_factory=list)
    enforcement: str = "auto"


@dataclass
class _ForeignKey:
    name: str = None
    columns: list = dc_field(default_factory=list)
    ref_unique_id: str = None
    referenced_columns: list = dc_field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass
class _Index:
    name: str = None
    columns: list = dc_field(default_factory=list)
    unique: bool = False


@dataclass
class _Node:
    unique_id: str = None
    resource_type: str = None
    package: str = None
    name: str = None
    database: Optional[str] = None
    schema: str = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Any = None
    tags: list = dc_field(default_factory=list)
    owner: Any = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Any = None
    original_file_path: Optional[str] = None


@dataclass
class _Manifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: Any = None
    target_name: Any = None
    adapter_type: Any = None
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)


def _fallback_new_metadata():
    return {"dmt_schema_version": 1, "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"}


def _has_types(obj):
    return all(hasattr(obj, n) for n in
               ("Node", "Column", "KeyConstraint", "ForeignKey", "Index", "Manifest"))


def _find_manifest_types():
    mod = sys.modules.get("manifest_types")
    if mod is not None and _has_types(mod):
        return mod
    for value in list(vars(dialect_core).values()):
        if isinstance(value, types.ModuleType) and _has_types(value):
            return value
    if _has_types(dialect_core):
        return dialect_core
    here = Path(dialect_core.__file__).resolve()
    for parent in here.parents:
        base = parent / "gen" / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        for path in (flat, pkg):
            if path.is_file():
                existing = sys.modules.get("manifest_types")
                if existing is not None and getattr(existing, "__file__", None) and \
                        os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                    return existing
                try:
                    return load_module(str(path), "manifest_types")
                except Exception:
                    break
    return types.SimpleNamespace(
        Node=_Node, Column=_Column, KeyConstraint=_KeyConstraint,
        ForeignKey=_ForeignKey, Index=_Index, Manifest=_Manifest,
        new_metadata=_fallback_new_metadata,
    )


def _restricted_capabilities():
    base = dialect_core.BaseDialect().capabilities
    alter_add = field(base, "alter_add")
    if isinstance(alter_add, dict):
        new_alter_add = dict(alter_add)
        new_alter_add["foreign_key"] = False
    else:
        new_alter_add = dataclasses.replace(alter_add, foreign_key=False)
    return dataclasses.replace(
        base,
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
            self.capabilities = caps

    dialect = RestrictedDialect()
    got = dialect.capabilities
    assert field(got, "indexes") is False
    assert field(got, "comments") is False
    assert field(got, "rename_column") is False
    assert field(field(got, "alter_add"), "foreign_key") is False
    return dialect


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
            mt.Column(name="order_id", type="bigint", nullable=False,
                      description="Order identifier"),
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


def test_unsupported_renderers_return_empty_or_raise():
    mt = _find_manifest_types()
    manifest, orders, fk, index = _build(mt)
    dialect = _make_dialect()
    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound

    assert dialect.create_index(orders, index) == []
    assert dialect.comment_table(orders) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "customer_id", "client_id")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")