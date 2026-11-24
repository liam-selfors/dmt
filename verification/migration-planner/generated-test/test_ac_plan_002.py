# hotdocs-criterion: sha256:071856b5380a74eab0fd66db05f99f997351837e6aed16b1adbaea92aabf13d8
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


def _build(mt):
    customer = _node(
        "customer",
        "core",
        [_column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["customer_id"],
                     "enforcement": "auto"},
    )
    orders = _node(
        "orders",
        "core",
        [_column("order_id", "bigint", nullable=False),
         _column("customer_id", "bigint", nullable=False)],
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
        indexes=[{"name": "ix_orders_c", "columns": ["customer_id"], "unique": False}],
    )
    region = _node(
        "region",
        "sales",
        [_column("region_id", "bigint", nullable=False)],
        description="R",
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


def _first_word_pair(sql):
    return " ".join(sql.strip().split()[:2]).upper()


def test_ac_plan_002_phase_order_for_created_tables():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    manifest, catalog = _build(mt)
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
    assert phases == ["create_schema", "create_schema"] + ["create_table"] * 5

    s1 = field(steps[0], "sql").strip()
    s2 = field(steps[1], "sql").strip()
    assert s1.upper().startswith("CREATE SCHEMA")
    assert s2.upper().startswith("CREATE SCHEMA")
    assert s1.split()[-1].strip('"') == "core"
    assert s2.split()[-1].strip('"') == "sales"

    ct = steps[2:]
    sqls = [field(s, "sql").strip() for s in ct]

    def find(prefix, needle):
        hits = [
            i for i, sql in enumerate(sqls)
            if sql.upper().startswith(prefix) and needle in sql.splitlines()[0]
        ]
        assert len(hits) == 1, (prefix, needle, sqls)
        return hits[0]

    i_customer = find("CREATE TABLE", "customer")
    i_orders = find("CREATE TABLE", "orders")
    i_index = find("CREATE INDEX", "ix_orders_c")
    i_region = find("CREATE TABLE", "region")
    i_comment = find("COMMENT ON TABLE", "region")

    assert sorted([i_customer, i_orders, i_index, i_region, i_comment]) == [0, 1, 2, 3, 4]
    assert i_customer < i_orders
    assert i_index == i_orders + 1
    assert i_comment == i_region + 1

    assert field(ct[i_customer], "relation_key") == "core.customer"
    assert field(ct[i_orders], "relation_key") == "core.orders"
    assert field(ct[i_index], "relation_key") == "core.orders"
    assert field(ct[i_region], "relation_key") == "sales.region"
    assert field(ct[i_comment], "relation_key") == "sales.region"
    for s in ct:
        assert field(s, "kind") == "create_table"