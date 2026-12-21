# hotdocs-criterion: sha256:e9fbccbb3bd3f751b5b4f639670545ac58edd48cc3f3cb57d1ebeea7db940b05
import dataclasses
import importlib.util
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _build(mt):
    def col(name, type_text, physical=None):
        meta = {"physical_type": physical} if physical else {}
        return mt.Column(name=name, type=type_text, nullable=True, meta=meta)

    # Catalog
    cat_customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        database=None,
        schema="core",
        columns=[col("id", "integer", "INTEGER")],
        original_file_path=None,
    )
    cat_orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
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
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "table.core.customer": cat_customer,
            "table.core.orders": cat_orders,
        },
    )

    # Desired manifest
    ent_customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=[col("id", "integer")],
        original_file_path="models/customer.yml",
    )
    ent_orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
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
        nodes={
            "entity.shop.customer": ent_customer,
            "entity.shop.orders": ent_orders,
        },
    )
    return manifest, catalog


def test_ac_plan_014_rebuild_failure_raises_plan_error():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    UnsupportedOperation = dc.UnsupportedOperation

    class LakeDialect(dc.BaseDialect):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.name = "lake"
            self.variant = None
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", alter_type=False
            )

        def alter_column_type(self, n, c, *, old=None):
            raise UnsupportedOperation("alter_column_type not supported on lake")

        def drop_constraint(self, n, kind, name):
            raise UnsupportedOperation("drop_constraint is not supported on lake")

    dialect = LakeDialect()
    manifest, catalog = _build(mt)

    try:
        with pytest.raises(migration_planner.PlanError) as info:
            migration_planner.plan(manifest, catalog, dialect)
    except UnsupportedOperation as exc:  # pragma: no cover - failure path
        pytest.fail("UnsupportedOperation escaped plan: " + repr(exc))

    err = info.value
    assert not isinstance(err, UnsupportedOperation)
    assert list(field(err, "messages")) == [
        "core.orders: cannot rebuild on lake: drop_constraint is not supported on lake"
    ]