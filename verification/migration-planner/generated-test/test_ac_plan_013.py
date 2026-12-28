# hotdocs-criterion: sha256:981925fdc8e82a24e6e05c9159ae857c999abad3545ac05c1afb348386f1a1f1
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_roots():
    starts = []
    planner_file = getattr(migration_planner, "__file__", None)
    if planner_file:
        starts.append(Path(planner_file).resolve())
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p not in seen:
                seen.append(p)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        gens = []
        if root.name == "gen":
            gens.append(root)
        gens.append(root / "gen")
        for gen in gens:
            base = gen / slug
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dep_path(slug)
    if existing is not None and getattr(existing, "__file__", None):
        if path is None or Path(existing.__file__).resolve() == path.resolve():
            return existing
    if path is None:
        if existing is not None:
            return existing
        pytest.fail("cannot locate dependency " + slug)
    return load_module(str(path), module_name)


def column(name, type_, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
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
        "meta": meta,
        "renamed_from": None,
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


def build_catalog(manifest_types):
    fk = {
        "name": "fk_old",
        "columns": ["id"],
        "ref_unique_id": "table.core.y",
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }
    nodes = {}
    for name in ("y", "z"):
        uid = "table.core." + name
        nodes[uid] = node(uid, "table", None, name, [column("id", "integer", "INTEGER")])
    nodes["table.core.orders"] = node(
        "table.core.orders",
        "table",
        None,
        "orders",
        [column("id", "integer", "INTEGER")],
        foreign_keys=[fk],
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return manifest_types.manifest_from_dict(d)


def build_manifest(manifest_types):
    nodes = {}
    for name in ("y", "z"):
        uid = "entity.shop." + name
        nodes[uid] = node(
            uid,
            "entity",
            "shop",
            name,
            [column("id", "integer"), column("note", "string")],
            path="models/" + name + ".yml",
        )
    nodes["entity.shop.orders"] = node(
        "entity.shop.orders",
        "entity",
        "shop",
        "orders",
        [column("id", "integer")],
        path="models/orders.yml",
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return manifest_types.manifest_from_dict(d)


def run_plan(select):
    manifest_types = load_dep("manifest-types")
    dialect_core = load_dep("dialect-core")
    return migration_planner.plan(
        build_manifest(manifest_types),
        build_catalog(manifest_types),
        dialect_core.BaseDialect(),
        select=select,
    )


def test_select_y_plans_only_its_add_column():
    p = run_plan(["entity.shop.y"])
    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "description") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "add_column"
    assert field(step, "unique_id") == "entity.shop.y"
    assert field(step, "relation_key") == "core.y"
    sql = field(step, "sql")
    assert sql.startswith("ALTER TABLE core.y ADD COLUMN note")
    reasons = field(step, "reasons")
    if reasons:
        assert field(reasons[0], "column") == "note"

    warnings = list(field(p, "warnings"))
    assert "drop_table changes are skipped when selecting" not in warnings

    enforcement = field(p, "enforcement")
    assert set(enforcement.keys()) == {"entity.shop.y"}


def test_select_orders_plans_only_the_fk_drop():
    p = run_plan(["entity.shop.orders"])
    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "description") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "drop_constraint"
    assert "fk_old" in field(step, "description")
    assert field(step, "sql") == "ALTER TABLE core.orders DROP CONSTRAINT fk_old"