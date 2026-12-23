# hotdocs-criterion: sha256:20319bd62cf1f261c44455cff7ca406f5912c6bec3f08da926c184f6de4d28f1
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
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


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


def _column(name, type_text="bigint", nullable=False):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, schema, columns, *, description="", primary_key=None,
          foreign_keys=None, indexes=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": schema, "source_name": None,
        "description": description, "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys or [], "checks": [], "indexes": indexes or [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifests(mt):
    customer = _node(
        "customer", "core", [_column("customer_id")],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
    )
    orders = _node(
        "orders", "core", [_column("order_id"), _column("customer_id")],
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["customer_id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        indexes=[{"name": "ix_orders_c", "columns": ["customer_id"], "unique": False}],
    )
    region = _node("region", "sales", [_column("region_id")], description="R")
    manifest_dict = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": orders,
            "entity.shop.customer": customer,
            "entity.shop.region": region,
        },
    }
    catalog_dict = {
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }
    return mt.manifest_from_dict(manifest_dict), mt.manifest_from_dict(catalog_dict)


def _norm(sql):
    return " ".join(sql.split())


def test_ac_plan_002_create_phase_order_for_new_tables():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")
    manifest, catalog = _build_manifests(mt)
    dialect = dc.BaseDialect()

    p = migration_planner.plan(manifest, catalog, dialect)
    steps = list(field(p, "steps"))

    assert len(steps) == 7, [field(s, "sql") for s in steps]
    assert [field(s, "index") for s in steps] == [1, 2, 3, 4, 5, 6, 7]
    for s in steps:
        assert field(s, "classification") == "additive"

    phases = [field(s, "phase") for s in steps]
    assert "index" not in phases
    assert "metadata" not in phases

    # Schemas first, sorted.
    assert phases[0] == "create_schema"
    assert phases[1] == "create_schema"
    assert field(steps[0], "kind") == "create_schema"
    assert field(steps[1], "kind") == "create_schema"
    assert field(steps[0], "relation_key") == "core"
    assert field(steps[1], "relation_key") == "sales"
    assert _norm(field(steps[0], "sql")) == "CREATE SCHEMA IF NOT EXISTS core"
    assert _norm(field(steps[1], "sql")) == "CREATE SCHEMA IF NOT EXISTS sales"

    # Five create_table-phase steps, one statement each.
    for s in steps[2:]:
        assert field(s, "phase") == "create_table"

    sqls = [_norm(field(s, "sql")) for s in steps]

    def find(pred):
        hits = [i for i, sql in enumerate(sqls) if pred(sql)]
        assert len(hits) == 1, (hits, sqls)
        return hits[0]

    customer_ct = find(lambda q: q.startswith("CREATE TABLE core.customer ("))
    orders_ct = find(lambda q: q.startswith("CREATE TABLE core.orders ("))
    orders_ix = find(lambda q: q.startswith("CREATE INDEX ix_orders_c ON core.orders"))
    region_ct = find(lambda q: q.startswith("CREATE TABLE sales.region ("))
    region_cm = find(lambda q: q.startswith("COMMENT ON TABLE sales.region IS"))

    assert {customer_ct, orders_ct, orders_ix, region_ct, region_cm} == {2, 3, 4, 5, 6}
    assert customer_ct < orders_ct
    assert orders_ix == orders_ct + 1
    assert region_cm == region_ct + 1
    assert sqls[region_cm] == "COMMENT ON TABLE sales.region IS 'R'"