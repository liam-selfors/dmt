# hotdocs-criterion: sha256:57d62d3f0b780a1cc09ce88141f883f54c2cd1db1527afa79183d3a081ee1488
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_="bigint", nullable=True, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": meta, "renamed_from": None,
    }


def _fk(name, columns, ref_unique_id, ref_columns):
    return {
        "name": name, "columns": list(columns), "ref_unique_id": ref_unique_id,
        "referenced_columns": list(ref_columns), "on_delete": "no_action",
        "on_update": "no_action", "cardinality": "many_to_one", "optional": False,
        "enforcement": "auto",
    }


def _node(unique_id, resource_type, name, columns, foreign_keys=None, package="shop", path=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type,
        "package": package, "name": name, "database": None, "schema": "core",
        "source_name": None, "description": "", "subject_area": None, "tags": [],
        "owner": None, "meta": {}, "columns": columns, "primary_key": None,
        "unique_keys": [], "foreign_keys": foreign_keys or [], "checks": [],
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": path,
    }


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {field(n, "unique_id") if not isinstance(n, dict) else n["unique_id"]: n for n in nodes},
    })


def _build():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    desired_orders = _node(
        "entity.shop.orders", "entity", "orders",
        [_column("id", nullable=False), _column("note", type_="string")],
        [_fk("fk_orders_customer", ["id"], "entity.shop.customer", ["id"])],
        path="models/orders.yml",
    )
    desired_customer = _node(
        "entity.shop.customer", "entity", "customer",
        [_column("id", nullable=False)],
        path="models/customer.yml",
    )
    manifest = _manifest(mt, "shop", [desired_orders, desired_customer])

    cat_orders = _node(
        "table.core.orders", "table", "orders",
        [_column("id", nullable=False, physical="BIGINT"),
         _column("legacy", physical="BIGINT")],
        [_fk("fk_old", ["legacy"], "table.core.old", ["id"])],
        package=None,
    )
    cat_old = _node(
        "table.core.old", "table", "old",
        [_column("id", nullable=False, physical="BIGINT")],
        package=None,
    )
    catalog = _manifest(mt, None, [cat_orders, cat_old])

    prev_orders = _node(
        "entity.shop.orders", "entity", "orders",
        [_column("id", nullable=False), _column("legacy")],
        [_fk("fk_old", ["legacy"], "entity.shop.old", ["id"])],
        path="models/orders.yml",
    )
    prev_old = _node(
        "entity.shop.old", "entity", "old",
        [_column("id", nullable=False)],
        path="models/old.yml",
    )
    previous = _manifest(mt, "shop", [prev_orders, prev_old])

    dialect = dc.BaseDialect()
    return manifest, catalog, previous, dialect


def _collapse(steps):
    runs = []
    for s in steps:
        key = (field(s, "phase"), field(s, "kind"), field(s, "description"))
        if runs and runs[-1][0] == key:
            runs[-1][1].append(s)
        else:
            runs.append((key, [s]))
    return runs


def test_ac_plan_003_phase_order():
    manifest, catalog, previous, dialect = _build()
    p = migration_planner.plan(manifest, catalog, dialect, previous=previous)

    steps = field(p, "steps")
    runs = _collapse(steps)
    observed = [(key[0], key[1]) for key, _ in runs]
    assert observed == [
        ("create_schema", "create_schema"),
        ("drop_constraint", "drop_constraint"),
        ("create_table", "create_table"),
        ("alter_column", "add_column"),
        ("add_constraint", "add_constraint"),
        ("drop", "drop_column"),
        ("drop", "drop_table"),
    ], observed

    def sql_of(run):
        return "\n".join(field(s, "sql") for s in run[1])

    # create_schema core
    assert "CREATE SCHEMA IF NOT EXISTS core" in sql_of(runs[0])
    assert field(runs[0][1][0], "relation_key") == "core"
    assert field(runs[0][1][0], "classification") == "additive"
    # drop_constraint fk_old
    assert "DROP CONSTRAINT fk_old" in sql_of(runs[1])
    # create_table customer
    assert "CREATE TABLE core.customer" in sql_of(runs[2])
    assert field(runs[2][1][0], "unique_id") == "entity.shop.customer"
    # add column note
    assert "ADD COLUMN note" in sql_of(runs[3])
    # add_constraint fk_orders_customer
    assert "ADD CONSTRAINT fk_orders_customer" in sql_of(runs[4])
    # drop column legacy
    assert "DROP COLUMN legacy" in sql_of(runs[5])
    # drop table core.old
    assert "DROP TABLE core.old" in sql_of(runs[6])
    assert field(runs[6][1][0], "relation_key") == "core.old"

    assert field(p, "has_destructive") is True
    summary = field(p, "summary")
    assert field(summary, "additive") == 4
    assert field(summary, "safe") == 1
    assert field(summary, "destructive") == 2