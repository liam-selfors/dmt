# hotdocs-criterion: sha256:b3a35dcfec14c479e336febee889f692347c14b7816ce0d404631c47ee847d30
import importlib.util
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
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, nullable=False):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, schema, columns, *, description="", primary_key=None,
          foreign_keys=None, indexes=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": indexes or [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_inputs(mt):
    customer = _node(
        "customer",
        "core",
        [_column("customer_id", "bigint")],
        primary_key={"name": "pk_customer", "columns": ["customer_id"],
                     "enforcement": "auto"},
    )
    orders = _node(
        "orders",
        "core",
        [_column("order_id", "bigint"), _column("customer_id", "bigint")],
        primary_key={"name": "pk_orders", "columns": ["order_id"],
                     "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["customer_id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        indexes=[{"name": "ix_orders_c", "columns": ["customer_id"],
                  "unique": False}],
    )
    region = _node(
        "region",
        "sales",
        [_column("region_id", "bigint")],
        description="R",
        primary_key={"name": "pk_region", "columns": ["region_id"],
                     "enforcement": "auto"},
    )
    manifest = mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": orders,
            "entity.shop.customer": customer,
            "entity.shop.region": region,
        },
    })
    catalog = mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })
    return manifest, catalog


def _first_line(sql):
    return sql.split("\n")[0].strip()


def test_ac_plan_002_phase_order_for_new_tables():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    manifest, catalog = _build_inputs(mt)
    dialect = dc.BaseDialect(quoting=False)

    p = migration_planner.plan(manifest, catalog, dialect)
    steps = list(field(p, "steps"))

    assert len(steps) == 7, [field(s, "sql") for s in steps]
    assert [field(s, "index") for s in steps] == [1, 2, 3, 4, 5, 6, 7]
    for s in steps:
        assert field(s, "classification") == "additive"

    phases = [field(s, "phase") for s in steps]
    assert "index" not in phases
    assert "metadata" not in phases

    # create_schema core, then create_schema sales
    for s, schema in zip(steps[:2], ["core", "sales"]):
        assert field(s, "phase") == "create_schema"
        assert field(s, "kind") == "create_schema"
        assert field(s, "sql").strip() == "CREATE SCHEMA IF NOT EXISTS " + schema

    # five create_table-phase steps, one statement each
    rest = steps[2:]
    for s in rest:
        assert field(s, "phase") == "create_table"
    sqls = [field(s, "sql") for s in rest]
    for sql in sqls:
        assert isinstance(sql, str)

    def position(pred):
        hits = [i for i, sql in enumerate(sqls) if pred(sql)]
        assert len(hits) == 1, (hits, sqls)
        return hits[0]

    i_customer = position(
        lambda sql: _first_line(sql).startswith("CREATE TABLE core.customer"))
    i_orders = position(
        lambda sql: _first_line(sql).startswith("CREATE TABLE core.orders"))
    i_index = position(
        lambda sql: _first_line(sql).startswith("CREATE INDEX ix_orders_c"))
    i_region = position(
        lambda sql: _first_line(sql).startswith("CREATE TABLE sales.region"))
    i_comment = position(
        lambda sql: _first_line(sql).startswith("COMMENT ON TABLE sales.region"))

    assert "ON core.orders" in sqls[i_index]
    assert "'R'" in sqls[i_comment]

    assert i_customer < i_orders
    assert i_index == i_orders + 1
    assert i_comment == i_region + 1
    assert sorted([i_customer, i_orders, i_index, i_region, i_comment]) == [0, 1, 2, 3, 4]

    assert field(rest[i_customer], "unique_id") == "entity.shop.customer"
    assert field(rest[i_orders], "unique_id") == "entity.shop.orders"
    assert field(rest[i_index], "unique_id") == "entity.shop.orders"
    assert field(rest[i_region], "unique_id") == "entity.shop.region"
    assert field(rest[i_comment], "unique_id") == "entity.shop.region"