# hotdocs-criterion: sha256:0dfc81a3889f58e5a5574d5c41ea9a8d55a7cc661c4cb1671c4408977ef59cba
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


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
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


def _step(index, phase, kind, classification, unique_id, relation_key, description):
    return migration_planner.PlanStep(
        index=index,
        phase=phase,
        kind=kind,
        classification=classification,
        unique_id=unique_id,
        relation_key=relation_key,
        sql="-- statement " + str(index),
        description=description,
        reasons=[],
    )


def test_group_steps_groups_runs_of_consecutive_steps():
    s1 = _step(1, "create_schema", "create_schema", "additive", None, "main",
               "create schema main")
    s2 = _step(2, "create_table", "create_table", "additive", "entity.shop.customer",
               "main.customer", "create table main.customer")
    s3 = _step(3, "create_table", "create_table", "additive", "entity.shop.customer",
               "main.customer", "create table main.customer")
    s4 = _step(4, "create_table", "create_table", "additive", "entity.shop.orders",
               "main.orders", "create table main.orders")
    s5 = {
        "index": 5,
        "phase": "create_table",
        "kind": "create_table",
        "classification": "additive",
        "unique_id": "entity.shop.orders",
        "relation_key": "main.orders",
        "sql": "-- statement 5",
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
    assert len(field(g1, "steps")) == 1
    assert field(g1, "steps")[0] is s1

    assert field(g2, "first") == 2
    assert field(g2, "last") == 3
    assert field(g2, "label") == "[2-3]"
    assert field(g2, "kind") == "create_table"
    assert field(g2, "classification") == "additive"
    assert field(g2, "unique_id") == "entity.shop.customer"
    assert list(field(g2, "steps")) == [s2, s3]
    assert field(g2, "steps")[0] is s2
    assert field(g2, "steps")[1] is s3

    assert field(g3, "first") == 4
    assert field(g3, "last") == 5
    assert field(g3, "label") == "[4-5]"
    assert field(g3, "description") == "create table main.orders"
    assert len(field(g3, "steps")) == 2
    assert field(g3, "steps")[0] is s4
    assert field(g3, "steps")[1] is s5

    assert migration_planner.group_steps([]) == []


def test_group_steps_splits_on_classification():
    s1 = _step(1, "alter_column", "add_column", "additive", "entity.shop.t",
               "main.t", "x")
    s2 = _step(2, "alter_column", "add_column", "safe", "entity.shop.t",
               "main.t", "x")
    groups = migration_planner.group_steps([s1, s2])
    assert len(groups) == 2
    assert field(groups[0], "label") == "[1]"
    assert field(groups[1], "label") == "[2]"


def test_plan_summary_and_render_sql_count_changes_not_statements():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    def entity(name, description):
        return manifest_types.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            database=None,
            schema="main",
            description=description,
            columns=[
                manifest_types.Column(
                    name=name + "_id", type="bigint", nullable=False, description=""
                )
            ],
            original_file_path="models/" + name + ".yml",
        )

    manifest = manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": entity("customer", "Customers of the shop"),
            "entity.shop.orders": entity("orders", "Orders placed by customers"),
        },
    )
    catalog = manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )
    dialect = dialect_core.BaseDialect()

    p = migration_planner.plan(manifest, catalog, dialect)

    assert dict(field(p, "summary")) == {"additive": 3, "safe": 0, "destructive": 0}

    sql = migration_planner.render_sql(p)
    lines = sql.splitlines()
    assert len(lines) >= 2
    assert lines[1] == "-- 3 additive, 0 safe, 0 destructive"
    assert "-- [1] additive: create schema main" in lines
    assert "-- [2-3] additive: create table main.customer" in lines
    assert "-- [4-5] additive: create table main.orders" in lines
    group_lines = [
        line for line in lines
        if line.startswith("-- [") and "] " in line
    ]
    assert group_lines == [
        "-- [1] additive: create schema main",
        "-- [2-3] additive: create table main.customer",
        "-- [4-5] additive: create table main.orders",
    ]