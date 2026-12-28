# hotdocs-criterion: sha256:2355d4e1ad1bdfa7ff88c69d7083e866d963fa777317d0fa524441ce98a1a3e4
"""AC-PLAN-003: steps are emitted in the phase order of Plan.md (R-PLAN-003)."""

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


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("cannot find dependency " + slug)


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


DEFAULTS = {"enforcement": "auto", "strict_constraints": False}


def build_inputs(mt):
    def col(name, type_, physical=None):
        meta = {"physical_type": physical} if physical else {}
        return mt.Column(name=name, type=type_, nullable=True, default=None, meta=meta)

    def entity(name, columns, foreign_keys=None):
        return mt.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            database=None,
            schema="core",
            columns=columns,
            foreign_keys=foreign_keys or [],
            original_file_path="models/" + name + ".yml",
        )

    def table(name, columns, foreign_keys=None):
        return mt.Node(
            unique_id="table.core." + name,
            resource_type="table",
            package=None,
            name=name,
            database=None,
            schema="core",
            columns=columns,
            foreign_keys=foreign_keys or [],
            original_file_path=None,
        )

    def fk(name, columns, ref, ref_columns):
        return mt.ForeignKey(
            name=name,
            columns=columns,
            ref_unique_id=ref,
            referenced_columns=ref_columns,
            on_delete="no_action",
            on_update="no_action",
            enforcement="auto",
        )

    def manifest(nodes, project_name="shop"):
        return mt.Manifest(
            metadata=mt.new_metadata(),
            project_name=project_name,
            target_name="dev",
            adapter_type="duckdb",
            defaults=dict(DEFAULTS),
            nodes={n.unique_id: n for n in nodes},
        )

    desired = manifest([
        entity(
            "orders",
            [col("id", "integer"), col("note", "string")],
            [fk("fk_orders_customer", ["id"], "entity.shop.customer", ["id"])],
        ),
        entity("customer", [col("id", "integer")]),
    ])
    catalog = manifest(
        [
            table(
                "orders",
                [col("id", "integer", "INTEGER"), col("legacy", "string", "VARCHAR")],
                [fk("fk_old", ["legacy"], "table.core.old", ["id"])],
            ),
            table("old", [col("id", "integer", "INTEGER")]),
        ],
        project_name=None,
    )
    previous = manifest([
        entity(
            "orders",
            [col("id", "integer"), col("legacy", "string")],
            [fk("fk_old", ["legacy"], "entity.shop.old", ["id"])],
        ),
        entity("old", [col("id", "integer")]),
    ])
    return desired, catalog, previous


def test_ac_plan_003_phase_order():
    mt = load_dep("manifest-types")
    dc = load_dep("dialect-core")
    desired, catalog, previous = build_inputs(mt)
    p = migration_planner.plan(desired, catalog, dc.BaseDialect(), previous=previous)

    steps = list(field(p, "steps"))
    got = [
        (field(s, "phase"), field(s, "kind"), field(s, "classification"),
         field(s, "relation_key"))
        for s in steps
    ]
    expected = [
        ("create_schema", "create_schema", "additive", "core"),
        ("drop_constraint", "drop_constraint", "safe", "core.orders"),
        ("create_table", "create_table", "additive", "core.customer"),
        ("alter_column", "add_column", "additive", "core.orders"),
        ("add_constraint", "add_constraint", "safe", "core.orders"),
        ("drop", "drop_column", "destructive", "core.orders"),
        ("drop", "drop_table", "destructive", "core.old"),
    ]
    assert got == expected, got

    assert [field(s, "index") for s in steps] == list(range(1, len(steps) + 1))

    sqls = [field(s, "sql") for s in steps]
    assert sqls[0] == "CREATE SCHEMA IF NOT EXISTS core"
    assert sqls[1] == "ALTER TABLE core.orders DROP CONSTRAINT fk_old"
    assert sqls[2].startswith("CREATE TABLE core.customer (")
    assert sqls[3] == "ALTER TABLE core.orders ADD COLUMN note VARCHAR"
    assert sqls[4] == (
        "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer "
        "FOREIGN KEY (id) REFERENCES core.customer (id)"
    )
    assert sqls[5] == "ALTER TABLE core.orders DROP COLUMN legacy"
    assert sqls[6] == "DROP TABLE core.old"

    fk_old_drops = [s for s in sqls if "DROP CONSTRAINT fk_old" in s]
    assert len(fk_old_drops) == 1

    assert field(p, "has_destructive") is True
    summary = field(p, "summary")
    assert {
        "additive": field(summary, "additive"),
        "safe": field(summary, "safe"),
        "destructive": field(summary, "destructive"),
    } == {"additive": 3, "safe": 2, "destructive": 2}