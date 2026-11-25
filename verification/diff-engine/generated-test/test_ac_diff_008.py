# hotdocs-criterion: sha256:5286e09336976d0003c9b680833335640f251fb2bb386fe48128e9d6fa8e65b2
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


def _load_dep(slug):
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


def _build():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    def col(name, type_text, physical, nullable=True, catalog=False):
        kwargs = dict(name=name, type=type_text, nullable=nullable)
        if catalog:
            kwargs["meta"] = {"physical_type": physical}
        return mt.Column(**kwargs)

    def orders_cols(catalog):
        return [
            col("id", "bigint", "BIGINT", nullable=False, catalog=catalog),
            col("customer_id", "bigint", "BIGINT", catalog=catalog),
            col("code", "string", "VARCHAR", catalog=catalog),
        ]

    def customer_cols(catalog):
        return [col("customer_id", "bigint", "BIGINT", nullable=False, catalog=catalog)]

    desired_customer = mt.Node(
        unique_id="entity.shop.customer", resource_type="entity", package="shop",
        name="customer", schema="core", columns=customer_cols(False),
        original_file_path="models/customer.yml",
    )
    desired_orders = mt.Node(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", schema="core", columns=orders_cols(False),
        foreign_keys=[mt.ForeignKey(
            name="fk_o_c", columns=["customer_id"],
            ref_unique_id="entity.shop.customer",
            referenced_columns=["customer_id"], enforcement="test",
        )],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(), project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": desired_customer,
            "entity.shop.orders": desired_orders,
        },
    )

    cat_customer = mt.Node(
        unique_id="table.core.customer", resource_type="table", package=None,
        name="customer", schema="core", columns=customer_cols(True),
        original_file_path=None,
    )
    cat_orders = mt.Node(
        unique_id="table.core.orders", resource_type="table", package=None,
        name="orders", schema="core", columns=orders_cols(True),
        unique_keys=[mt.KeyConstraint(name="stray", columns=["code"], enforcement="auto")],
        foreign_keys=[mt.ForeignKey(
            name="o_c_fkey", columns=["customer_id"],
            ref_unique_id="table.core.customer",
            referenced_columns=["customer_id"],
        )],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(), project_name=None, target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "table.core.customer": cat_customer,
            "table.core.orders": cat_orders,
        },
    )

    dialect = dc.BaseDialect()
    modes = {
        "entity.shop.customer": {},
        "entity.shop.orders": {"fk_o_c": "test"},
    }
    return manifest, catalog, dialect, modes


def test_ac_diff_008_test_mode_match_and_undeclared_key_are_dropped():
    manifest, catalog, dialect, modes = _build()

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]
    drop_names = set()
    for c in drops:
        detail = field(c, "detail")
        drop_names.add(field(detail, "name"))

    assert "o_c_fkey" in drop_names, changes
    assert "stray" in drop_names, changes

    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    assert adds == [], adds