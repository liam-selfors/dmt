# hotdocs-criterion: sha256:c64efe0bb8f5a2757f5a17e69f043be01ce88c6847edfafbc87dbacf0364656a
import importlib.util
import os
import sys
import types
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


REQUIRED_ATTRS = {
    "manifest-types": ("manifest_from_dict", "new_metadata", "manifest_to_dict"),
    "dialect-core": ("BaseDialect", "resolve_enforcement", "Capabilities"),
}


def _is_dep(module, slug):
    if not isinstance(module, types.ModuleType):
        return False
    return all(hasattr(module, a) for a in REQUIRED_ATTRS[slug])


def _from_sys_modules(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if _is_dep(existing, slug):
        return existing
    for mod in list(sys.modules.values()):
        if _is_dep(mod, slug):
            return mod
    return None


def _from_planner_globals(slug):
    for value in list(vars(migration_planner).values()):
        if _is_dep(value, slug):
            return value
    return None


def _candidate_roots():
    roots = []
    starts = [Path(migration_planner.__file__).resolve(), Path(__file__).resolve()]
    for start in starts:
        for p in start.parents:
            if p not in roots:
                roots.append(p)
    cwd = Path(os.getcwd()).resolve()
    for p in [cwd] + list(cwd.parents):
        if p not in roots:
            roots.append(p)
    return roots


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        bases = []
        if root.name == "gen":
            bases.append(root / slug)
        bases.append(root / "gen" / slug)
        for base in bases:
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _trigger_planner_loading():
    try:
        migration_planner.plan(None, None, None)
    except Exception:
        pass


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    found = _from_sys_modules(slug) or _from_planner_globals(slug)
    if found is not None:
        return found
    _trigger_planner_loading()
    found = _from_sys_modules(slug) or _from_planner_globals(slug)
    if found is not None:
        return found
    path = _dep_path(slug)
    if path is not None:
        existing = sys.modules.get(module_name)
        existing_file = getattr(existing, "__file__", None) if existing else None
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
        return load_module(str(path), module_name)
    pytest.fail("cannot locate dependency " + slug)


@pytest.fixture
def deps():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")
    return manifest_types, dialect_core


def _column(name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {
        "name": name,
        "type": type_text,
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


def _node(unique_id, resource_type, package, name, columns, foreign_keys, path):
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
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def _catalog(manifest_types):
    fk_old = {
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
    for name in ["y", "z"]:
        uid = "table.core." + name
        nodes[uid] = _node(
            uid, "table", None, name, [_column("id", "integer", "INTEGER")], [], None
        )
    nodes["table.core.orders"] = _node(
        "table.core.orders",
        "table",
        None,
        "orders",
        [_column("id", "integer", "INTEGER")],
        [fk_old],
        None,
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


def _manifest(manifest_types):
    nodes = {}
    for name in ["y", "z"]:
        uid = "entity.shop." + name
        nodes[uid] = _node(
            uid,
            "entity",
            "shop",
            name,
            [_column("id", "integer"), _column("note", "string")],
            [],
            "models/" + name + ".yml",
        )
    nodes["entity.shop.orders"] = _node(
        "entity.shop.orders",
        "entity",
        "shop",
        "orders",
        [_column("id", "integer")],
        [],
        "models/orders.yml",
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


def _keys(mapping):
    if isinstance(mapping, dict):
        return set(mapping.keys())
    return set(vars(mapping).keys())


def test_select_y_plans_only_y_add_column_and_enforcement(deps):
    manifest_types, dialect_core = deps
    p = migration_planner.plan(
        _manifest(manifest_types),
        _catalog(manifest_types),
        dialect_core.BaseDialect(),
        select=["entity.shop.y"],
    )
    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "kind") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "add_column"
    assert field(step, "unique_id") == "entity.shop.y"
    assert field(step, "relation_key") == "core.y"
    assert "ALTER TABLE core.y ADD COLUMN note" in field(step, "sql")

    warnings = list(field(p, "warnings"))
    assert not any(
        "drop_table changes are skipped when selecting" in w for w in warnings
    ), warnings

    assert _keys(field(p, "enforcement")) == {"entity.shop.y"}


def test_select_orders_plans_only_drop_constraint_fk_old(deps):
    manifest_types, dialect_core = deps
    p = migration_planner.plan(
        _manifest(manifest_types),
        _catalog(manifest_types),
        dialect_core.BaseDialect(),
        select=["entity.shop.orders"],
    )
    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "kind") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "drop_constraint"
    assert "fk_old" in field(step, "description")
    assert field(step, "sql") == "ALTER TABLE core.orders DROP CONSTRAINT fk_old"