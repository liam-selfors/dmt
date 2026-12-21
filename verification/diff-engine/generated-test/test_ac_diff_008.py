# hotdocs-criterion: sha256:6df58f15c9e95c0dfabee869655ed84209aa4f0b93b19bdc938e421c9c391ab9
"""AC-DIFF-008: a matched test-mode foreign key and an undeclared catalog
unique key are both dropped, and nothing is added."""

import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _metadata(mt):
    return mt.new_metadata()


def test_ac_diff_008_test_mode_fk_and_stray_unique_are_dropped():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    def orders_columns():
        return [
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=True),
            mt.Column(name="code", type="string", nullable=True),
        ]

    def customers_columns():
        return [mt.Column(name="id", type="bigint", nullable=False)]

    desired_orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=orders_columns(),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o_c",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customers",
                referenced_columns=["id"],
                enforcement="test",
            )
        ],
        original_file_path="models/orders.yml",
    )
    desired_customers = mt.Node(
        unique_id="entity.shop.customers",
        resource_type="entity",
        package="shop",
        name="customers",
        schema="core",
        columns=customers_columns(),
        original_file_path="models/customers.yml",
    )
    manifest = mt.Manifest(
        metadata=_metadata(mt),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.orders": desired_orders,
            "entity.shop.customers": desired_customers,
        },
    )

    catalog_orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=orders_columns(),
        unique_keys=[
            mt.KeyConstraint(name="stray", columns=["code"], enforcement="auto")
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="o_c_fkey",
                columns=["customer_id"],
                ref_unique_id="table.core.customers",
                referenced_columns=["id"],
            )
        ],
        original_file_path=None,
    )
    catalog_customers = mt.Node(
        unique_id="table.core.customers",
        resource_type="table",
        package=None,
        name="customers",
        schema="core",
        columns=customers_columns(),
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=_metadata(mt),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "table.core.orders": catalog_orders,
            "table.core.customers": catalog_customers,
        },
    )

    dialect = dc.BaseDialect()
    assert dialect.capabilities.drop_constraint is True

    modes = {
        "entity.shop.orders": {"fk_o_c": "test"},
        "entity.shop.customers": {},
    }

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    dropped = [
        field(field(c, "detail"), "name")
        for c in changes
        if field(c, "kind") == "drop_constraint"
    ]
    assert "o_c_fkey" in dropped, changes
    assert "stray" in dropped, changes

    added = [c for c in changes if field(c, "kind") == "add_constraint"]
    assert added == [], added