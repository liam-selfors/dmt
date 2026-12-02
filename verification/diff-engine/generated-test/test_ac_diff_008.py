# hotdocs-criterion: sha256:cb03a21efd78895ed9d0a484b9fb7b0bbbad77e243b180ee8a7bffbb532c5e86
"""AC-DIFF-008: a desired foreign key of mode `test` whose catalog match exists,
plus an undeclared catalog unique key, both produce drop_constraint and no
add_constraint is emitted."""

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
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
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


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _columns(mt):
    return [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="customer_id", type="bigint", nullable=True),
        mt.Column(name="code", type="string", nullable=True),
    ]


def _customer_columns(mt):
    return [mt.Column(name="customer_id", type="bigint", nullable=False)]


def _build():
    mt = _dep("manifest-types")

    desired_orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=_columns(mt),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o_c",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
                enforcement="test",
            )
        ],
        original_file_path="models/orders.yml",
    )
    desired_customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=_customer_columns(mt),
        original_file_path="models/customer.yml",
    )
    manifest = mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.orders": desired_orders,
            "entity.shop.customer": desired_customer,
        },
    )

    catalog_orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        columns=_columns(mt),
        unique_keys=[mt.KeyConstraint(name="stray", columns=["code"], enforcement="auto")],
        foreign_keys=[
            mt.ForeignKey(
                name="o_c_fkey",
                columns=["customer_id"],
                ref_unique_id="table.core.customer",
                referenced_columns=["customer_id"],
            )
        ],
        original_file_path=None,
    )
    catalog_customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        database=None,
        schema="core",
        columns=_customer_columns(mt),
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "table.core.orders": catalog_orders,
            "table.core.customer": catalog_customer,
        },
    )
    return manifest, catalog


def test_ac_diff_008_test_mode_match_and_stray_key_are_dropped():
    dc = _dep("dialect-core")
    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "drop_constraint") is True

    manifest, catalog = _build()
    modes = {
        "entity.shop.orders": {"fk_o_c": "test"},
        "entity.shop.customer": {},
    }

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]
    drop_names = sorted(field(field(c, "detail"), "name") for c in drops)
    assert "o_c_fkey" in drop_names, changes
    assert "stray" in drop_names, changes
    assert drop_names.count("o_c_fkey") == 1, changes
    assert drop_names.count("stray") == 1, changes
    assert set(drop_names) == {"o_c_fkey", "stray"}, changes

    for c in drops:
        assert field(c, "classification") == "safe"

    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    assert adds == [], changes