# hotdocs-criterion: sha256:e7777097a1fa6e6565eaef653d6cf7762f26ec5193a010a973007b831de6720c
"""AC-DIFF-008: a foreign key of mode test matching a catalog foreign key, and a
catalog unique key not declared in the model, are both dropped; nothing is added."""

import importlib.util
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


def load_dep(slug):
    module_name = slug.replace("-", "_")
    gen = _gen_dir()
    path = None
    for s in (slug, "comp-" + slug):
        base = gen / s
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path = flat
            break
        if pkg.is_file():
            path = pkg
            break
    assert path is not None, "dependency " + slug + " not found under " + str(gen)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _columns(mt):
    return [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="customer_id", type="bigint", nullable=True),
        mt.Column(name="code", type="string", nullable=True),
    ]


def _catalog_columns(mt):
    return [
        mt.Column(name="id", type="bigint", nullable=False, meta={"physical_type": "BIGINT"}),
        mt.Column(name="customer_id", type="bigint", nullable=True, meta={"physical_type": "BIGINT"}),
        mt.Column(name="code", type="string", nullable=True, meta={"physical_type": "VARCHAR"}),
    ]


def test_ac_diff_008_test_mode_fk_and_stray_unique_are_dropped():
    mt = load_dep("manifest-types")
    dc = load_dep("dialect-core")

    defaults = {"enforcement": "auto", "strict_constraints": False}

    # Desired manifest
    customers = mt.Node(
        unique_id="entity.shop.customers", resource_type="entity", package="shop",
        name="customers", schema="core",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        original_file_path="models/customers.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", schema="core",
        columns=_columns(mt),
        foreign_keys=[mt.ForeignKey(
            name="fk_o_c", columns=["customer_id"],
            ref_unique_id="entity.shop.customers", referenced_columns=["customer_id"],
            enforcement="test",
        )],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(), project_name="shop", target_name="dev",
        adapter_type="duckdb", defaults=defaults,
        nodes={"entity.shop.customers": customers, "entity.shop.orders": orders},
    )

    # Catalog
    cat_customers = mt.Node(
        unique_id="table.core.customers", resource_type="table", package=None,
        name="customers", schema="core",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False,
                           meta={"physical_type": "BIGINT"})],
        original_file_path=None,
    )
    cat_orders = mt.Node(
        unique_id="table.core.orders", resource_type="table", package=None,
        name="orders", schema="core",
        columns=_catalog_columns(mt),
        unique_keys=[mt.KeyConstraint(name="stray", columns=["code"], enforcement="auto")],
        foreign_keys=[mt.ForeignKey(
            name="o_c_fkey", columns=["customer_id"],
            ref_unique_id="table.core.customers", referenced_columns=["customer_id"],
        )],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(), project_name=None, target_name="dev",
        adapter_type="duckdb", defaults=defaults,
        nodes={"table.core.customers": cat_customers, "table.core.orders": cat_orders},
    )

    dialect = dc.BaseDialect()
    assert field(field(dialect, "capabilities"), "drop_constraint") is True

    modes = {
        "entity.shop.customers": {},
        "entity.shop.orders": {"fk_o_c": "test"},
    }

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]
    dropped_names = [field(field(c, "detail"), "name") for c in drops]
    assert "o_c_fkey" in dropped_names, changes
    assert "stray" in dropped_names, changes
    for c in drops:
        if field(field(c, "detail"), "name") in ("o_c_fkey", "stray"):
            assert field(c, "relation_key") == "core.orders"
            assert field(c, "classification") == "safe"

    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    assert adds == [], adds