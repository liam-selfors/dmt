# hotdocs-criterion: sha256:32ccbb22a7583c6ab3ddda668e0a07f65ea88565f266791fe09a75a30d9cccd8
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


def _column(name, type_text, nullable=True):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, schema, columns, *, description="", primary_key=None,
          foreign_keys=None, indexes=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": schema,
        "source_name": None, "description": description, "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys or [], "checks": [],
        "indexes": indexes or [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": "models/" + name + ".yml",
    }


def _build_inputs():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    customer = _node(
        "customer", "core",
        [_column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["customer_id"],
                     "enforcement": "auto"},
    )
    orders = _node(
        "orders", "core",
        [_column("order_id", "bigint", nullable=False),
         _column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_orders", "columns": ["order_id"],
                     "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["customer_id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False,
            "enforcement": "auto",
        }],
        indexes=[{"name": "ix_orders_c", "columns": ["customer_id"], "unique": False}],
    )
    region = _node(
        "region", "sales",
        [_column("region_id", "bigint", nullable=False)],
        description="R",
    )

    manifest = mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": orders,
            "entity.shop.customer": customer,
            "entity.shop.region": region,
        },
    })
    catalog = mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })
    dialect = dc.BaseDialect()
    return manifest, catalog, dialect


def test_ac_plan_002_create_phase_order():
    manifest, catalog, dialect = _build_inputs()
    p = migration_planner.plan(manifest, catalog, dialect)
    steps = list(field(p, "steps"))

    assert len(steps) == 7, [field(s, "sql") for s in steps]
    assert [field(s, "index") for s in steps] == [1, 2, 3, 4, 5, 6, 7]
    assert all(field(s, "classification") == "additive" for s in steps)

    phases = [field(s, "phase") for s in steps]
    assert phases[:2] == ["create_schema", "create_schema"]
    assert phases[2:] == ["create_table"] * 5
    assert "index" not in phases
    assert "metadata" not in phases

    sqls = [field(s, "sql").strip() for s in steps]
    assert sqls[0].startswith("CREATE SCHEMA IF NOT EXISTS core"), sqls[0]
    assert sqls[0].rstrip(";").strip().endswith("core")
    assert sqls[1].startswith("CREATE SCHEMA IF NOT EXISTS sales"), sqls[1]
    assert sqls[1].rstrip(";").strip().endswith("sales")

    rest = sqls[2:]

    def position(prefix):
        hits = [i for i, s in enumerate(rest) if s.startswith(prefix)]
        assert len(hits) == 1, (prefix, rest)
        return hits[0]

    customer_ct = position("CREATE TABLE core.customer ")
    orders_ct = position("CREATE TABLE core.orders ")
    orders_ix = position("CREATE INDEX ix_orders_c ")
    region_ct = position("CREATE TABLE sales.region ")
    region_cm = position("COMMENT ON TABLE sales.region ")

    assert customer_ct < orders_ct
    assert orders_ix == orders_ct + 1
    assert region_cm == region_ct + 1
    assert sorted([customer_ct, orders_ct, orders_ix, region_ct, region_cm]) == [0, 1, 2, 3, 4]