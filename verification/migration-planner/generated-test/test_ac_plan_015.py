# hotdocs-criterion: sha256:5b881861c8bdb5c9f7f0a32252407526ea00aa0e96baf8194e782e325def8464
import dataclasses
import importlib.util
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


def find_gen():
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    for p in here.parents:
        cand = p / "gen"
        if (cand / "manifest-types").is_dir():
            return cand
    for p in [Path.cwd()] + list(Path.cwd().parents):
        cand = p / "gen"
        if (cand / "manifest-types").is_dir():
            return cand
    return None


def dep(slug, required_attr):
    name = slug.replace("-", "_")
    existing = sys.modules.get(name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    gen = find_gen()
    assert gen is not None, "cannot locate gen directory for " + slug
    base = gen / slug
    flat = base / (name + ".py")
    path = flat if flat.is_file() else base / name / "__init__.py"
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), name)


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
        can_be_refused=False,
    )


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
        "can_be_refused": False,
    }


def test_group_steps_splits_runs():
    s1 = make_step(1, "create_schema", "create_schema", "additive", None, "main",
                   "CREATE SCHEMA IF NOT EXISTS main", "create schema main")
    s2 = make_step(2, "create_table", "create_table", "additive", "entity.shop.customer",
                   "main.customer", "CREATE TABLE main.customer (\n  id INTEGER\n)",
                   "create table main.customer")
    s3 = make_step(3, "create_table", "create_table", "additive", "entity.shop.customer",
                   "main.customer", "COMMENT ON TABLE main.customer IS 'Customers'",
                   "create table main.customer")
    s4 = make_step(4, "create_table", "create_table", "additive", "entity.shop.orders",
                   "main.orders", "CREATE TABLE main.orders (\n  id INTEGER\n)",
                   "create table main.orders")
    s5 = step_dict(5, "create_table", "create_table", "additive", "entity.shop.orders",
                   "main.orders", "COMMENT ON TABLE main.orders IS 'Orders'",
                   "create table main.orders")

    groups = migration_planner.group_steps([s1, s2, s3, s4, s5])
    assert len(groups) == 3

    g1, g2, g3 = groups
    assert field(g1, "first") == 1
    assert field(g1, "last") == 1
    assert field(g1, "label") == "[1]"
    assert field(g1, "description") == "create schema main"
    assert len(field(g1, "steps")) == 1
    assert field(field(g1, "steps")[0], "index") == 1

    assert field(g2, "first") == 2
    assert field(g2, "last") == 3
    assert field(g2, "label") == "[2-3]"
    assert field(g2, "kind") == "create_table"
    assert field(g2, "classification") == "additive"
    assert field(g2, "unique_id") == "entity.shop.customer"
    assert [field(s, "index") for s in field(g2, "steps")] == [2, 3]

    assert field(g3, "first") == 4
    assert field(g3, "last") == 5
    assert field(g3, "label") == "[4-5]"
    assert field(g3, "description") == "create table main.orders"
    assert [field(s, "index") for s in field(g3, "steps")] == [4, 5]

    assert migration_planner.group_steps([]) == []


def test_group_steps_splits_on_classification():
    s1 = make_step(1, "alter_column", "add_column", "additive", "entity.shop.t",
                   "main.t", "ALTER TABLE main.t ADD COLUMN x INTEGER", "x")
    s2 = make_step(2, "alter_column", "add_column", "safe", "entity.shop.t",
                   "main.t", "ALTER TABLE main.t ADD COLUMN x INTEGER", "x")
    groups = migration_planner.group_steps([s1, s2])
    assert [field(g, "label") for g in groups] == ["[1]", "[2]"]


def test_plan_summary_counts_changes():
    mt = dep("manifest-types", "Manifest")
    dc = dep("dialect-core", "BaseDialect")

    class Duck(dc.BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = dataclasses.replace(dc.BaseDialect.capabilities, dialect="duckdb")

    def entity(name, description):
        return mt.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            database=None,
            schema="main",
            source_name=None,
            description=description,
            columns=[mt.Column(name="id", type="integer")],
            original_file_path="models/" + name + ".yml",
        )

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": entity("customer", "Customers"),
            "entity.shop.orders": entity("orders", "Orders"),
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

    p = migration_planner.plan(manifest, catalog, Duck())
    assert dict(field(p, "summary")) == {"additive": 3, "safe": 0, "destructive": 0}

    sql = migration_planner.render_sql(p)
    lines = sql.splitlines()
    assert lines[1] == "-- 3 additive, 0 safe, 0 destructive"

    expected = [
        "-- [1] additive: create schema main",
        "-- [2-3] additive: create table main.customer",
        "-- [4-5] additive: create table main.orders",
    ]
    group_lines = [line for line in lines if line.startswith("-- [")]
    assert group_lines == expected