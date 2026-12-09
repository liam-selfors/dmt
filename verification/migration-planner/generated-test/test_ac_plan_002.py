# hotdocs-criterion: sha256:8077d7e94f625cc540c6fe9382f1a4607e2ea5d8ecb7539bc5326b09350feb76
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
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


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


def _column(name, type_text, nullable=True, description=""):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": description, "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, schema, columns, *, primary_key=None, foreign_keys=None,
          indexes=None, description=""):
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


def test_ac_plan_002_create_table_phase_holds_indexes_and_comments():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    customer = _node(
        "customer", "core",
        [_column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
    )
    orders = _node(
        "orders", "core",
        [_column("order_id", "bigint", nullable=False),
         _column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["customer_id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        indexes=[{"name": "ix_orders_c", "columns": ["customer_id"], "unique": False}],
    )
    region = _node(
        "region", "sales",
        [_column("region_id", "integer", nullable=False)],
        description="R",
    )

    manifest = manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": orders,
            "entity.shop.customer": customer,
            "entity.shop.region": region,
        },
    })
    catalog = manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })

    dialect = dialect_core.BaseDialect()
    p = migration_planner.plan(manifest, catalog, dialect,
                               repo_root=str(_gen_dir().parent))
    steps = list(field(p, "steps"))

    assert len(steps) == 7, [field(s, "sql") for s in steps]
    assert [field(s, "index") for s in steps] == [1, 2, 3, 4, 5, 6, 7]
    for s in steps:
        assert field(s, "classification") == "additive"

    phases = [field(s, "phase") for s in steps]
    assert phases == ["create_schema", "create_schema"] + ["create_table"] * 5
    assert "index" not in phases
    assert "metadata" not in phases

    sqls = [field(s, "sql").strip() for s in steps]
    assert sqls[0] == "CREATE SCHEMA IF NOT EXISTS core"
    assert sqls[1] == "CREATE SCHEMA IF NOT EXISTS sales"

    table_sqls = sqls[2:]

    def position(prefix):
        hits = [i for i, s in enumerate(table_sqls) if s.startswith(prefix)]
        assert len(hits) == 1, (prefix, table_sqls)
        return hits[0]

    i_customer = position("CREATE TABLE core.customer")
    i_orders = position("CREATE TABLE core.orders")
    i_index = position("CREATE INDEX ix_orders_c ON core.orders")
    i_region = position("CREATE TABLE sales.region")
    i_comment = position("COMMENT ON TABLE sales.region IS 'R'")

    assert i_customer < i_orders
    assert i_index == i_orders + 1
    assert i_comment == i_region + 1
    assert sorted([i_customer, i_orders, i_index, i_region, i_comment]) == [0, 1, 2, 3, 4]

    assert field(steps[2 + i_customer], "unique_id") == "entity.shop.customer"
    assert field(steps[2 + i_orders], "unique_id") == "entity.shop.orders"
    assert field(steps[2 + i_index], "unique_id") == "entity.shop.orders"
    assert field(steps[2 + i_region], "unique_id") == "entity.shop.region"
    assert field(steps[2 + i_comment], "unique_id") == "entity.shop.region"