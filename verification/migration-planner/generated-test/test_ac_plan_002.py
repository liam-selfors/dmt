# hotdocs-criterion: sha256:d3de88c9534e692421fbfdb843b1d295a78be56d7d19871c61aa4f65f1892956
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _build():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        description="",
        columns=[mt.Column(name="customer_id", type="integer", nullable=False)],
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
            mt.Column(name="order_id", type="integer"),
            mt.Column(name="customer_id", type="integer"),
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
            )
        ],
        indexes=[mt.Index(name="ix_orders_c", columns=["customer_id"])],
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
        columns=[mt.Column(name="region_id", type="integer")],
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
    return manifest, catalog, dc.BaseDialect()


def test_ac_plan_002_phase_order_for_new_tables():
    manifest, catalog, dialect = _build()
    p = migration_planner.plan(manifest, catalog, dialect)
    steps = list(field(p, "steps"))

    assert len(steps) == 7, [field(s, "sql") for s in steps]
    assert [field(s, "index") for s in steps] == [1, 2, 3, 4, 5, 6, 7]
    for s in steps:
        assert field(s, "classification") == "additive"

    phases = [field(s, "phase") for s in steps]
    assert "index" not in phases
    assert "metadata" not in phases

    # create_schema core, then sales
    assert phases[0] == "create_schema"
    assert phases[1] == "create_schema"
    assert field(steps[0], "kind") == "create_schema"
    assert field(steps[1], "kind") == "create_schema"
    assert field(steps[0], "relation_key") == "core"
    assert field(steps[1], "relation_key") == "sales"

    # five create_table-phase steps
    rest = steps[2:]
    for s in rest:
        assert field(s, "phase") == "create_table"
    sqls = [field(s, "sql") for s in rest]

    def first_line(sql):
        return sql.split("\n")[0].strip()

    def find(pred):
        hits = [i for i, sql in enumerate(sqls) if pred(sql)]
        assert len(hits) == 1, sqls
        return hits[0]

    i_customer = find(lambda q: first_line(q).startswith("CREATE TABLE") and "customer" in first_line(q))
    i_orders = find(lambda q: first_line(q).startswith("CREATE TABLE") and "orders" in first_line(q))
    i_region = find(lambda q: first_line(q).startswith("CREATE TABLE") and "region" in first_line(q))
    i_index = find(lambda q: q.strip().startswith("CREATE INDEX") and "ix_orders_c" in q)
    i_comment = find(lambda q: q.strip().startswith("COMMENT ON TABLE") and "region" in q)

    assert i_customer < i_orders
    assert i_index == i_orders + 1
    assert i_comment == i_region + 1

    assert field(rest[i_customer], "relation_key") == "core.customer"
    assert field(rest[i_orders], "relation_key") == "core.orders"
    assert field(rest[i_index], "relation_key") == "core.orders"
    assert field(rest[i_region], "relation_key") == "sales.region"
    assert field(rest[i_comment], "relation_key") == "sales.region"
    assert "'R'" in sqls[i_comment]