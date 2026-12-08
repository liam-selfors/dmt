# hotdocs-criterion: sha256:39835189e1ac93912e3e184611c349782823745e7142698efbda4ce6e6e87718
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
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def col(name, type_, physical=None):
    return {
        "name": name,
        "type": type_,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {"physical_type": physical} if physical else {},
        "renamed_from": None,
    }


def fk(name, columns, ref, ref_columns):
    return {
        "name": name,
        "columns": columns,
        "ref_unique_id": ref,
        "referenced_columns": ref_columns,
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def node(unique_id, resource_type, package, name, columns, foreign_keys=None, path=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def manifest_dict(mt, project_name, nodes):
    return {
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def test_ac_plan_003_phase_order():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    catalog = mt.manifest_from_dict(
        manifest_dict(
            mt,
            None,
            [
                node(
                    "table.core.orders",
                    "table",
                    None,
                    "orders",
                    [col("id", "bigint", "BIGINT"), col("legacy", "string", "VARCHAR")],
                    [fk("fk_old", ["legacy"], "table.core.old", ["id"])],
                ),
                node("table.core.old", "table", None, "old", [col("id", "bigint", "BIGINT")]),
            ],
        )
    )

    previous = mt.manifest_from_dict(
        manifest_dict(
            mt,
            "shop",
            [
                node(
                    "entity.shop.orders",
                    "entity",
                    "shop",
                    "orders",
                    [col("id", "bigint"), col("legacy", "string")],
                    [fk("fk_old", ["legacy"], "entity.shop.old", ["id"])],
                    "models/orders.yml",
                ),
                node("entity.shop.old", "entity", "shop", "old", [col("id", "bigint")], None, "models/old.yml"),
            ],
        )
    )

    manifest = mt.manifest_from_dict(
        manifest_dict(
            mt,
            "shop",
            [
                node(
                    "entity.shop.orders",
                    "entity",
                    "shop",
                    "orders",
                    [col("id", "bigint"), col("note", "string")],
                    [fk("fk_orders_customer", ["id"], "entity.shop.customer", ["id"])],
                    "models/orders.yml",
                ),
                node(
                    "entity.shop.customer",
                    "entity",
                    "shop",
                    "customer",
                    [col("id", "bigint")],
                    None,
                    "models/customer.yml",
                ),
            ],
        )
    )

    dialect = dc.BaseDialect()
    p = migration_planner.plan(manifest, catalog, dialect, previous=previous)

    steps = list(field(p, "steps"))
    groups = migration_planner.group_steps(steps)

    def group_sql(g):
        return "\n".join(field(s, "sql") for s in field(g, "steps"))

    def group_phase(g):
        phases = {field(s, "phase") for s in field(g, "steps")}
        assert len(phases) == 1, phases
        return phases.pop()

    phases = [group_phase(g) for g in groups]
    assert phases == [
        "create_schema",
        "drop_constraint",
        "create_table",
        "alter_column",
        "add_constraint",
        "drop",
        "drop",
    ], [(group_phase(g), group_sql(g)) for g in groups]

    sqls = [group_sql(g) for g in groups]
    assert "CREATE SCHEMA IF NOT EXISTS core" in sqls[0]
    assert "DROP CONSTRAINT fk_old" in sqls[1]
    assert "CREATE TABLE core.customer" in sqls[2]
    assert "ADD COLUMN note" in sqls[3]
    assert "ADD CONSTRAINT fk_orders_customer" in sqls[4]
    assert "DROP COLUMN legacy" in sqls[5]
    assert "DROP TABLE core.old" in sqls[6]

    classes = [field(g, "classification") for g in groups]
    assert classes == [
        "additive",
        "safe",
        "additive",
        "additive",
        "additive",
        "destructive",
        "destructive",
    ]

    assert field(p, "has_destructive") is True
    summary = field(p, "summary")
    assert field(summary, "additive") == 4
    assert field(summary, "safe") == 1
    assert field(summary, "destructive") == 2