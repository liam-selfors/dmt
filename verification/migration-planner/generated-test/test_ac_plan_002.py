# hotdocs-criterion: sha256:3d252afddfcb70fe2ee90075e26b9cb377de4add20cf31a8390cb5a86569f67e
import importlib.util
import os
import sys
from pathlib import Path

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


def _build(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        description="",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        description="",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
            )
        ],
        indexes=[mt.Index(name="ix_orders_c", columns=["customer_id"], unique=False)],
        original_file_path="models/orders.yml",
    )
    region = mt.Node(
        unique_id="entity.shop.region",
        resource_type="entity",
        package="shop",
        name="region",
        database=None,
        schema="sales",
        description="R",
        columns=[mt.Column(name="region_id", type="integer", nullable=False)],
        original_file_path="models/region.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.orders": orders,
            "entity.shop.customer": customer,
            "entity.shop.region": region,
        },
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )
    return manifest, catalog


def _index_of(sqls, prefix):
    matches = [i for i, s in enumerate(sqls) if s.startswith(prefix)]
    assert len(matches) == 1, (prefix, sqls)
    return matches[0]


def test_ac_plan_002_phase_order_for_new_tables():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    manifest, catalog = _build(mt)

    p = migration_planner.plan(manifest, catalog, dc.BaseDialect())
    steps = list(field(p, "steps"))

    assert len(steps) == 7, [field(s, "sql") for s in steps]
    assert [field(s, "index") for s in steps] == [1, 2, 3, 4, 5, 6, 7]
    for s in steps:
        assert field(s, "classification") == "additive"

    phases = [field(s, "phase") for s in steps]
    sqls = [field(s, "sql") for s in steps]

    assert phases[0] == "create_schema"
    assert phases[1] == "create_schema"
    assert sqls[0] == "CREATE SCHEMA IF NOT EXISTS core"
    assert sqls[1] == "CREATE SCHEMA IF NOT EXISTS sales"

    assert phases[2:] == ["create_table"] * 5
    assert "index" not in phases
    assert "metadata" not in phases

    i_customer = _index_of(sqls, "CREATE TABLE core.customer (")
    i_orders = _index_of(sqls, "CREATE TABLE core.orders (")
    i_index = _index_of(sqls, "CREATE INDEX ix_orders_c ON core.orders")
    i_region = _index_of(sqls, "CREATE TABLE sales.region (")
    i_comment = _index_of(sqls, "COMMENT ON TABLE sales.region IS")

    for i in (i_customer, i_orders, i_index, i_region, i_comment):
        assert i >= 2

    assert i_customer < i_orders
    assert i_index == i_orders + 1
    assert i_comment == i_region + 1

    assert field(steps[i_customer], "unique_id") == "entity.shop.customer"
    assert field(steps[i_orders], "unique_id") == "entity.shop.orders"
    assert field(steps[i_index], "unique_id") == "entity.shop.orders"
    assert field(steps[i_region], "unique_id") == "entity.shop.region"
    assert field(steps[i_comment], "unique_id") == "entity.shop.region"