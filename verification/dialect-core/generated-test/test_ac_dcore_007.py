# hotdocs-criterion: sha256:696efb3db19e82862380b5eb908dcc6fc9d2398b698e6bc5e8a4a1963e188416
import copy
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
        gen = next(
            p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
        )
    except StopIteration:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return None
    try:
        return load_module(str(path), "manifest_types")
    except Exception:
        return None


def _build_objects():
    mt = _load_manifest_types()
    if mt is not None:
        try:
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
                              description="Customer id"),
                ],
                primary_key=mt.KeyConstraint(name="pk_customer",
                                             columns=["customer_id"]),
                original_file_path="models/customer.yml",
            )
            fk = mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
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
                description="All orders",
                columns=[
                    mt.Column(name="order_id", type="bigint", nullable=False,
                              description="Order id"),
                    mt.Column(name="customer_id", type="bigint", nullable=False,
                              description="Customer"),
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
            return orders, fk, index, manifest
        except Exception:
            pass

    def col(name, desc):
        return SimpleNamespace(
            name=name, type="bigint", nullable=False, default=None, identity=False,
            description=desc, classification=None, tags=[], accepted_values=None,
            meta={}, renamed_from=None,
        )

    def node(uid, name, desc, columns, pk, fks, idx):
        return SimpleNamespace(
            unique_id=uid, resource_type="entity", package="shop", name=name,
            database=None, schema="core", source_name=None, description=desc,
            subject_area=None, tags=[], owner=None, meta={}, columns=columns,
            primary_key=pk, unique_keys=[], foreign_keys=fks, checks=[],
            indexes=idx, physical={}, grants=[], renamed_from=None,
            original_file_path="models/" + name + ".yml",
        )

    customer = node(
        "entity.shop.customer", "customer", "Customers",
        [col("customer_id", "Customer id")],
        SimpleNamespace(name="pk_customer", columns=["customer_id"], enforcement="auto"),
        [], [],
    )
    fk = SimpleNamespace(
        name="fk_orders_customer", columns=["customer_id"],
        ref_unique_id="entity.shop.customer", referenced_columns=["customer_id"],
        on_delete="no_action", on_update="no_action", cardinality="many_to_one",
        optional=False, enforcement="auto",
    )
    index = SimpleNamespace(name="ix_orders_customer_id", columns=["customer_id"],
                            unique=False)
    orders = node(
        "entity.shop.orders", "orders", "All orders",
        [col("order_id", "Order id"), col("customer_id", "Customer")],
        SimpleNamespace(name="pk_orders", columns=["order_id"], enforcement="auto"),
        [fk], [index],
    )
    manifest = SimpleNamespace(
        metadata={"dmt_schema_version": 1, "dmt_version": "0.1.0",
                  "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        project_name="shop", target_name="dev", adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return orders, fk, index, manifest


def _restricted_capabilities():
    base_caps = dialect_core.BaseDialect().capabilities
    alter_add = copy.deepcopy(field(base_caps, "alter_add"))
    alter_add["foreign_key"] = False
    return dataclasses.replace(
        base_caps,
        modes=copy.deepcopy(field(base_caps, "modes")),
        defaults=copy.deepcopy(field(base_caps, "defaults")),
        inline=copy.deepcopy(field(base_caps, "inline")),
        alter_add=alter_add,
        indexes=False,
        comments=False,
        rename_column=False,
    )


def _make_dialect():
    caps = _restricted_capabilities()

    class RestrictedDialect(dialect_core.BaseDialect):
        capabilities = caps

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.capabilities = caps

    return RestrictedDialect()


def test_unsupported_renderers_return_empty_or_raise():
    dialect = _make_dialect()
    caps = dialect.capabilities
    assert field(caps, "indexes") is False
    assert field(caps, "comments") is False
    assert field(caps, "rename_column") is False
    assert field(caps, "alter_add")["foreign_key"] is False

    orders, fk, index, manifest = _build_objects()
    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound

    # Unsupported create_index and comment_table return [] (description is non-empty).
    assert dialect.create_index(orders, index) == []
    assert dialect.comment_table(orders) == []

    # rename_column and add_constraint(foreign_key) raise UnsupportedOperation.
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "customer_id", "client_id")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")