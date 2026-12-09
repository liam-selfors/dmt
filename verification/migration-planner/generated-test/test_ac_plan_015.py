# hotdocs-criterion: sha256:bc0d2b57d8f986c8724de4e1159d50ca67b5a99888cf00d498023834dc11ae5f
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def find_gen():
    try:
        here = Path(migration_planner.__file__).resolve()
    except Exception:
        here = None
    if here is not None:
        for p in here.parents:
            if p.name == "gen":
                return p
    candidate = Path.cwd() / "gen"
    if candidate.is_dir():
        return candidate
    return None


def load_dependency(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def make_step(index, phase, kind, classification, unique_id, relation_key, sql, description):
    return migration_planner.PlanStep(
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


def assert_same_steps(actual, expected):
    actual = list(actual)
    assert len(actual) == len(expected)
    for a, e in zip(actual, expected):
        assert a is e or a == e


def test_group_steps_runs_and_labels():
    s1 = make_step(1, "create_schema", "create_schema", "additive", None, "main",
                   "CREATE SCHEMA IF NOT EXISTS main", "create schema main")
    s2 = make_step(2, "create_table", "create_table", "additive", "entity.shop.customer",
                   "main.customer", "CREATE TABLE main.customer (\n  id BIGINT\n)",
                   "create table main.customer")
    s3 = make_step(3, "create_table", "create_table", "additive", "entity.shop.customer",
                   "main.customer", "COMMENT ON TABLE main.customer IS 'Customers'",
                   "create table main.customer")
    s4 = make_step(4, "create_table", "create_table", "additive", "entity.shop.orders",
                   "main.orders", "CREATE TABLE main.orders (\n  id BIGINT\n)",
                   "create table main.orders")
    s5 = {
        "index": 5,
        "phase": "create_table",
        "kind": "create_table",
        "classification": "additive",
        "unique_id": "entity.shop.orders",
        "relation_key": "main.orders",
        "sql": "COMMENT ON TABLE main.orders IS 'Orders'",
        "description": "create table main.orders",
        "reasons": [],
    }

    groups = migration_planner.group_steps([s1, s2, s3, s4, s5])
    assert len(groups) == 3

    g1, g2, g3 = groups
    assert field(g1, "first") == 1
    assert field(g1, "last") == 1
    assert field(g1, "label") == "[1]"
    assert field(g1, "description") == "create schema main"
    assert_same_steps(field(g1, "steps"), [s1])

    assert field(g2, "first") == 2
    assert field(g2, "last") == 3
    assert field(g2, "label") == "[2-3]"
    assert field(g2, "kind") == "create_table"
    assert field(g2, "classification") == "additive"
    assert field(g2, "unique_id") == "entity.shop.customer"
    assert field(g2, "description") == "create table main.customer"
    assert_same_steps(field(g2, "steps"), [s2, s3])

    assert field(g3, "first") == 4
    assert field(g3, "last") == 5
    assert field(g3, "label") == "[4-5]"
    assert field(g3, "description") == "create table main.orders"
    assert_same_steps(field(g3, "steps"), [s4, s5])

    assert migration_planner.group_steps([]) == []


def test_group_steps_splits_on_classification():
    s1 = make_step(1, "alter_column", "add_column", "additive", "entity.shop.t",
                   "main.t", "ALTER TABLE main.t ADD COLUMN a INTEGER", "x")
    s2 = make_step(2, "alter_column", "add_column", "safe", "entity.shop.t",
                   "main.t", "ALTER TABLE main.t ADD COLUMN b INTEGER", "x")
    groups = migration_planner.group_steps([s1, s2])
    assert len(groups) == 2
    assert field(groups[0], "label") == "[1]"
    assert field(groups[1], "label") == "[2]"


def test_plan_summary_and_render_sql_count_changes():
    gen = find_gen()
    if gen is None:
        pytest.skip("no gen directory to load dependencies from")
    repo_root = str(gen.parent)
    mt = load_dependency(gen, "manifest-types")
    dc = load_dependency(gen, "dialect-core")

    def entity(name, description):
        return mt.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            database=None,
            schema="main",
            description=description,
            columns=[mt.Column(name=name + "_id", type="bigint", nullable=False)],
            original_file_path="models/" + name + ".yml",
        )

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": entity("customer", "Customers of the shop"),
            "entity.shop.orders": entity("orders", "Orders placed by customers"),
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
    dialect = dc.BaseDialect()

    p = migration_planner.plan(manifest, catalog, dialect, repo_root=repo_root)

    assert dict(field(p, "summary")) == {"additive": 3, "safe": 0, "destructive": 0}

    sql = migration_planner.render_sql(p)
    lines = sql.splitlines()
    assert len(lines) >= 2
    assert lines[1] == "-- 3 additive, 0 safe, 0 destructive"
    assert "-- [1] additive: create schema main" in lines
    assert "-- [2-3] additive: create table main.customer" in lines
    assert "-- [4-5] additive: create table main.orders" in lines