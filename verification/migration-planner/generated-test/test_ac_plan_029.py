# hotdocs-criterion: sha256:ec4ca08c792d83c4dbb3d40e01c0a66e426a7866b7dd9904b3feab275dfa827e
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
    dirs = []
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    for p in Path(__file__).resolve().parents:
        g = p / "gen"
        if g.is_dir():
            dirs.append(g)
    return dirs


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _column(name):
    return {
        "name": name,
        "type": "integer",
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _entity(name, pk_name, fk_name, ref_name, database):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": database,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("id"), _column("other_id")],
        "primary_key": {"name": pk_name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [
            {
                "name": fk_name,
                "columns": ["other_id"],
                "ref_unique_id": "entity.shop." + ref_name,
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest(manifest_types, database=None):
    return manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {
                "entity.shop.a": _entity("a", "pk_a", "fk_a_b", "b", database),
                "entity.shop.b": _entity("b", "pk_b", "fk_b_a", "a", database),
            },
        }
    )


def _catalog(manifest_types):
    return manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": None,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )


def _tuple(step):
    return (
        field(step, "phase"),
        field(step, "kind"),
        field(step, "classification"),
        field(step, "unique_id"),
        field(step, "relation_key"),
        field(step, "description"),
    )


def test_ac_plan_029_planner_added_steps():
    manifest_types = _dep("manifest-types")
    dialect_core = _dep("dialect-core")
    p = migration_planner.plan(
        _manifest(manifest_types), _catalog(manifest_types), dialect_core.BaseDialect()
    )
    steps = list(field(p, "steps"))
    assert steps, "plan has no steps"

    first = steps[0]
    assert _tuple(first) == (
        "create_schema",
        "create_schema",
        "additive",
        None,
        "core",
        "create schema core",
    )
    assert list(field(first, "reasons")) == []

    fk_steps = [s for s in steps if field(s, "phase") == "add_constraint"]
    expected = {
        (
            "add_constraint",
            "add_constraint",
            "additive",
            "entity.shop.a",
            "core.a",
            "add foreign_key fk_a_b on core.a",
        ),
        (
            "add_constraint",
            "add_constraint",
            "additive",
            "entity.shop.b",
            "core.b",
            "add foreign_key fk_b_a on core.b",
        ),
    }
    assert len(fk_steps) == 2
    assert {_tuple(s) for s in fk_steps} == expected
    for s in fk_steps:
        assert list(field(s, "reasons")) == []

    summary = field(p, "summary")
    assert field(summary, "additive") == 5


def test_ac_plan_029_create_schema_with_database():
    manifest_types = _dep("manifest-types")
    dialect_core = _dep("dialect-core")
    p = migration_planner.plan(
        _manifest(manifest_types, database="wh"),
        _catalog(manifest_types),
        dialect_core.BaseDialect(),
    )
    steps = list(field(p, "steps"))
    assert steps, "plan has no steps"
    first = steps[0]
    assert field(first, "relation_key") == "wh.core"
    assert field(first, "description") == "create schema wh.core"