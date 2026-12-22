# hotdocs-criterion: sha256:5500512f3efb82f73b9ffafd0219d18d585e3953965f7c8952d12fc063be6903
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


def _load_dependency(slug):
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
    # Desired (project) manifest
    customers = mt.Node(
        unique_id="entity.shop.customers",
        resource_type="entity",
        package="shop",
        name="customers",
        schema="core",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(
            name="pk_customers", columns=["customer_id"], enforcement="native"
        ),
        original_file_path="models/customers.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="code", type="string", nullable=True),
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o_c",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customers",
                referenced_columns=["customer_id"],
                enforcement="test",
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
        nodes={customers.unique_id: customers, orders.unique_id: orders},
    )

    # Catalog
    cat_customers = mt.Node(
        unique_id="table.core.customers",
        resource_type="table",
        package=None,
        name="customers",
        schema="core",
        columns=[
            mt.Column(
                name="customer_id",
                type="bigint",
                nullable=False,
                meta={"physical_type": "BIGINT"},
            )
        ],
        primary_key=mt.KeyConstraint(
            name="pk_customers", columns=["customer_id"], enforcement="auto"
        ),
        original_file_path=None,
    )
    cat_orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=[
            mt.Column(
                name="order_id",
                type="bigint",
                nullable=False,
                meta={"physical_type": "BIGINT"},
            ),
            mt.Column(
                name="customer_id",
                type="bigint",
                nullable=False,
                meta={"physical_type": "BIGINT"},
            ),
            mt.Column(
                name="code",
                type="string",
                nullable=True,
                meta={"physical_type": "VARCHAR"},
            ),
        ],
        unique_keys=[
            mt.KeyConstraint(name="stray", columns=["code"], enforcement="auto")
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="o_c_fkey",
                columns=["customer_id"],
                ref_unique_id="table.core.customers",
                referenced_columns=["customer_id"],
            )
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type=None,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={cat_customers.unique_id: cat_customers, cat_orders.unique_id: cat_orders},
    )
    modes = {
        "entity.shop.customers": {"pk_customers": "native"},
        "entity.shop.orders": {"fk_o_c": "test"},
    }
    return manifest, catalog, modes


def test_ac_diff_008_unmatched_and_test_mode_constraints_are_dropped():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")
    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "drop_constraint") is True

    manifest, catalog, modes = _build(mt)

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    drop_names = set()
    for change in changes:
        if field(change, "kind") == "drop_constraint":
            detail = field(change, "detail")
            drop_names.add(field(detail, "name"))

    assert "o_c_fkey" in drop_names, changes
    assert "stray" in drop_names, changes

    add_constraints = [c for c in changes if field(c, "kind") == "add_constraint"]
    assert add_constraints == [], changes