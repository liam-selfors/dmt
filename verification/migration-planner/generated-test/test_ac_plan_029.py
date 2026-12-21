# hotdocs-criterion: sha256:2383b10c5170dabf4d2b2f0a461177ceb648b2d4f5d332b60cf0f02cdd19c3f6
import importlib.util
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


def _gen_dirs():
    here = Path(migration_planner.__file__).resolve()
    found = []
    for p in here.parents:
        if p.name == "gen" and p not in found:
            found.append(p)
    for p in here.parents:
        g = p / "gen"
        if g.is_dir() and g not in found:
            found.append(g)
    g = Path.cwd() / "gen"
    if g.is_dir() and g not in found:
        found.append(g)
    return found


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("cannot locate dependency " + slug)


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _node_dict(name, other, database):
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
        "columns": [
            {"name": "id", "type": "integer", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "other_id", "type": "integer", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
        ],
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [
            {"name": "fk_" + name + "_" + other, "columns": ["other_id"],
             "ref_unique_id": "entity.shop." + other, "referenced_columns": ["id"],
             "on_delete": "no_action", "on_update": "no_action",
             "cardinality": "many_to_one", "optional": False, "enforcement": "auto"}
        ],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest(mt, database):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.a": _node_dict("a", "b", database),
            "entity.shop.b": _node_dict("b", "a", database),
        },
    })


def _catalog(mt):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })


def _tuple(step):
    return (
        field(step, "phase"),
        field(step, "kind"),
        field(step, "classification"),
        field(step, "unique_id"),
        field(step, "relation_key"),
        field(step, "description"),
    )


def _run(database):
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    return migration_planner.plan(_manifest(mt, database), _catalog(mt), dc.BaseDialect())


def test_ac_plan_029_planner_added_steps_without_database():
    p = _run(None)
    steps = list(field(p, "steps"))
    assert steps, "plan has no steps"

    first = steps[0]
    assert _tuple(first) == (
        "create_schema", "create_schema", "additive", None, "core", "create schema core",
    )
    assert list(field(first, "reasons")) == []

    fk_steps = [s for s in steps if field(s, "phase") == "add_constraint"]
    expected = [
        ("add_constraint", "add_constraint", "additive", "entity.shop.a", "core.a",
         "add foreign_key fk_a_b on core.a"),
        ("add_constraint", "add_constraint", "additive", "entity.shop.b", "core.b",
         "add foreign_key fk_b_a on core.b"),
    ]
    assert sorted(_tuple(s) for s in fk_steps) == sorted(expected)
    for s in fk_steps:
        assert list(field(s, "reasons")) == []

    summary = field(p, "summary")
    assert field(summary, "additive") == 5


def test_ac_plan_029_create_schema_with_database():
    p = _run("wh")
    steps = list(field(p, "steps"))
    assert steps, "plan has no steps"
    first = steps[0]
    assert field(first, "phase") == "create_schema"
    assert field(first, "kind") == "create_schema"
    assert field(first, "relation_key") == "wh.core"
    assert field(first, "description") == "create schema wh.core"
    assert list(field(first, "reasons")) == []