# hotdocs-criterion: sha256:af717f2dba35c5a164af430700631230b4658aa372e818e28a3385cea67d4d9c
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


def _candidate_gen_dirs():
    seen = []
    starts = [Path(migration_planner.__file__).resolve(), Path(__file__).resolve(), Path(os.getcwd()).resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(flat, module_name)
        if pkg.is_file():
            return load_module(pkg, module_name)
    raise AssertionError("cannot locate dependency " + slug)


def build_manifest(mt):
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        description="New",
        columns=[mt.Column(name="id", type="integer", description="Key")],
        grants=[mt.Grant(privilege="select", to=["analyst"])],
        original_file_path="models/orders.yml",
    )
    wh_items = mt.Node(
        unique_id="entity.shop.wh_items",
        resource_type="entity",
        package="shop",
        name="wh_items",
        database="wh",
        schema="core",
        description="",
        columns=[mt.Column(name="id", type="integer")],
        original_file_path="models/wh_items.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={orders.unique_id: orders, wh_items.unique_id: wh_items},
    )


def build_catalog(mt):
    orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        description="Old",
        columns=[
            mt.Column(
                name="id",
                type="integer",
                description="",
                meta={"physical_type": "INTEGER"},
            )
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={orders.unique_id: orders},
    )


def test_ac_plan_012_phase_order_schema_create_and_metadata():
    mt = load_dependency("manifest-types")
    dc = load_dependency("dialect-core")

    manifest = build_manifest(mt)
    catalog = build_catalog(mt)
    dialect = dc.BaseDialect()

    p = migration_planner.plan(manifest, catalog, dialect)
    steps = list(field(p, "steps"))
    assert len(steps) >= 2, steps

    first = steps[0]
    assert field(first, "kind") == "create_schema"
    assert field(first, "phase") == "create_schema"
    assert field(first, "sql") == "CREATE SCHEMA IF NOT EXISTS wh.core"

    second = steps[1]
    assert field(second, "phase") == "create_table"
    assert field(second, "kind") == "create_table"
    assert field(second, "unique_id") == "entity.shop.wh_items"
    assert field(second, "relation_key") == "wh.core.wh_items"

    metadata_orders = [
        s for s in steps
        if field(s, "phase") == "metadata"
        and (field(s, "unique_id") == "entity.shop.orders"
             or field(s, "relation_key") == "core.orders")
    ]
    assert [field(s, "sql") for s in metadata_orders] == [
        "COMMENT ON TABLE core.orders IS 'New'",
        "COMMENT ON COLUMN core.orders.id IS 'Key'",
        "GRANT SELECT ON TABLE core.orders TO analyst",
    ]

    for s in steps:
        kind = field(s, "kind")
        sql = field(s, "sql") or ""
        rk = field(s, "relation_key")
        uid = field(s, "unique_id")
        is_orders = rk == "core.orders" or uid in ("entity.shop.orders", "table.core.orders")
        if is_orders:
            assert kind not in ("drop_table", "rebuild_table", "create_table"), s
        assert "DROP TABLE core.orders" not in sql, s
        assert "CREATE TABLE core.orders" not in sql, s
        assert "core.orders__dmt_new" not in sql, s