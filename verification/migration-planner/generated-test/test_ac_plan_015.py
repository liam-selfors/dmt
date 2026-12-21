# hotdocs-criterion: sha256:35b1d837f2120c2063cfd52d7b1f96217fcca599bf798a39f23220874b2cea39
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


def make_step(index, phase, kind, classification, unique_id, relation_key, sql, description):
    kw = dict(
        index=index,
        phase=phase,
        kind=kind,
        classification=classification,
        unique_id=unique_id,
        relation_key=relation_key,
        sql=sql,
        description=description,
        reasons=[],
    )
    cls = getattr(migration_planner, "PlanStep", None)
    if cls is None:
        return kw
    return cls(**kw)


def step_dict(index, phase, kind, classification, unique_id, relation_key, sql, description):
    return {
        "index": index,
        "phase": phase,
        "kind": kind,
        "classification": classification,
        "unique_id": unique_id,
        "relation_key": relation_key,
        "sql": sql,
        "description": description,
        "reasons": [],
    }


def test_group_steps_runs_and_labels():
    s1 = make_step(1, "create_schema", "create_schema", "additive", None, None,
                   "CREATE SCHEMA IF NOT EXISTS main", "create schema main")
    s2 = make_step(2, "create_table", "create_table", "additive", "entity.shop.customer",
                   "main.customer", "CREATE TABLE main.customer (\n  id INTEGER\n)",
                   "create table main.customer")
    s3 = make_step(3, "create_table", "create_table", "additive", "entity.shop.customer",
                   "main.customer", "COMMENT ON TABLE main.customer IS 'c'",
                   "create table main.customer")
    s4 = make_step(4, "create_table", "create_table", "additive", "entity.shop.orders",
                   "main.orders", "CREATE TABLE main.orders (\n  id INTEGER\n)",
                   "create table main.orders")
    s5 = step_dict(5, "create_table", "create_table", "additive", "entity.shop.orders",
                   "main.orders", "COMMENT ON TABLE main.orders IS 'o'",
                   "create table main.orders")

    groups = migration_planner.group_steps([s1, s2, s3, s4, s5])
    assert len(groups) == 3

    g1, g2, g3 = groups
    assert field(g1, "first") == 1
    assert field(g1, "last") == 1
    assert field(g1, "label") == "[1]"
    assert field(g1, "description") == "create schema main"
    assert field(g1, "kind") == "create_schema"
    assert field(g1, "classification") == "additive"
    assert field(g1, "unique_id") is None
    assert len(field(g1, "steps")) == 1
    assert list(field(g1, "steps")) == [s1]

    assert field(g2, "first") == 2
    assert field(g2, "last") == 3
    assert field(g2, "label") == "[2-3]"
    assert field(g2, "kind") == "create_table"
    assert field(g2, "classification") == "additive"
    assert field(g2, "unique_id") == "entity.shop.customer"
    assert field(g2, "description") == "create table main.customer"
    assert list(field(g2, "steps")) == [s2, s3]

    assert field(g3, "first") == 4
    assert field(g3, "last") == 5
    assert field(g3, "label") == "[4-5]"
    assert field(g3, "description") == "create table main.orders"
    assert field(g3, "unique_id") == "entity.shop.orders"
    assert list(field(g3, "steps")) == [s4, s5]

    assert migration_planner.group_steps([]) == []


def test_group_steps_splits_on_classification():
    s1 = make_step(1, "alter_column", "add_column", "additive", "entity.shop.t", "main.t",
                   "ALTER TABLE main.t ADD COLUMN a INTEGER", "x")
    s2 = make_step(2, "alter_column", "add_column", "safe", "entity.shop.t", "main.t",
                   "ALTER TABLE main.t ADD COLUMN b INTEGER", "x")
    groups = migration_planner.group_steps([s1, s2])
    assert len(groups) == 2
    assert [field(g, "label") for g in groups] == ["[1]", "[2]"]


def _column(name):
    return {
        "name": name, "type": "integer", "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _entity(name, description):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "main", "source_name": None,
        "description": description, "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": [_column("id")], "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": "models/" + name + ".yml",
    }


def test_plan_summary_and_render_sql_count_changes():
    manifest_types = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": _entity("customer", "Customers"),
            "entity.shop.orders": _entity("orders", "Orders"),
        },
    })
    catalog = manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })
    dialect = dialect_core.BaseDialect()

    p = migration_planner.plan(manifest, catalog, dialect)
    assert dict(field(p, "summary")) == {"additive": 3, "safe": 0, "destructive": 0}

    lines = migration_planner.render_sql(p).splitlines()
    assert lines[1] == "-- 3 additive, 0 safe, 0 destructive"
    expected = [
        "-- [1] additive: create schema main",
        "-- [2-3] additive: create table main.customer",
        "-- [4-5] additive: create table main.orders",
    ]
    for line in expected:
        assert line in lines
    group_lines = [line for line in lines if line.startswith("-- [")]
    assert group_lines == expected