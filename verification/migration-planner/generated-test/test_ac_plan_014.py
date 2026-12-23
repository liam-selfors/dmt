# hotdocs-criterion: sha256:5a9e62e9978aad07b15dbd2a8b83f0d78a9f2e5e279d35588271bbe32990d6da
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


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
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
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


def _build(mt):
    def col(name, type_text, physical=None):
        meta = {"physical_type": physical} if physical else {}
        return mt.Column(name=name, type=type_text, nullable=True, meta=meta)

    # desired manifest
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[col("id", "integer")],
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[col("id", "integer"), col("amount", "decimal(12,2)")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o_c",
                columns=["id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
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

    # catalog
    cat_customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        name="customer",
        schema="core",
        columns=[col("id", "integer", "INTEGER")],
    )
    cat_orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        name="orders",
        schema="core",
        columns=[
            col("id", "integer", "INTEGER"),
            col("amount", "decimal(10,2)", "DECIMAL(10,2)"),
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o_c",
                columns=["id"],
                ref_unique_id="table.core.customer",
                referenced_columns=["id"],
            )
        ],
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={cat_customer.unique_id: cat_customer, cat_orders.unique_id: cat_orders},
    )
    return manifest, catalog


def test_ac_plan_014_rebuild_failure_raises_plan_error():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    class LakeDialect(dc.BaseDialect):
        name = "lake"
        variant = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "lake"
            self.variant = None
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", alter_type=False
            )

        def alter_column_type(self, n, c, *, old=None):
            raise dc.UnsupportedOperation("alter_column_type is not supported on lake")

        def drop_constraint(self, n, kind, name):
            raise dc.UnsupportedOperation("drop_constraint is not supported on lake")

    manifest, catalog = _build(mt)
    dialect = LakeDialect()

    with pytest.raises(Exception) as excinfo:
        migration_planner.plan(manifest, catalog, dialect)

    exc = excinfo.value
    assert isinstance(exc, migration_planner.PlanError), repr(exc)
    assert not isinstance(exc, dc.UnsupportedOperation), repr(exc)
    assert list(field(exc, "messages")) == [
        "core.orders: cannot rebuild on lake: drop_constraint is not supported on lake"
    ]