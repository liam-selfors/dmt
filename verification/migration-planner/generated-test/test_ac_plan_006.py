# hotdocs-criterion: sha256:d229d4e6325a3184a4cedc460f9aa52fa615f519cfa573fb6d33b9a7fe25fe6a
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


def _gen_dir():
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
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


def _column(name, type_, nullable, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _entity(name, columns):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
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
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _table(name, columns):
    return {
        "unique_id": "table.core." + name,
        "resource_type": "table",
        "package": None,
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
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {field(n, "unique_id"): n for n in nodes},
    })


def test_ac_plan_006_select_skips_drop_table_and_plans_only_selected():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    x_cols = [_column("id", "bigint", False)]
    y_old_cols = [_column("id", "bigint", False)]
    y_new_cols = [_column("id", "bigint", False), _column("note", "string", True)]

    manifest = _manifest(mt, "shop", [_entity("y", y_new_cols)])
    previous = _manifest(mt, "shop", [_entity("x", x_cols), _entity("y", y_old_cols)])
    catalog = _manifest(mt, None, [
        _table("x", [_column("id", "bigint", False, "BIGINT")]),
        _table("y", [_column("id", "bigint", False, "BIGINT")]),
    ])

    dialect = dc.BaseDialect()

    p = migration_planner.plan(
        manifest, catalog, dialect, previous=previous, select=["entity.shop.y"]
    )

    steps = list(field(p, "steps"))
    assert steps, "expected at least one step for the add_column change"
    for s in steps:
        assert field(s, "kind") == "add_column", field(s, "kind")
        assert field(s, "unique_id") == "entity.shop.y"
        assert field(s, "relation_key") == "core.y"
        assert field(s, "kind") != "drop_table"

    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1
    assert field(groups[0], "kind") == "add_column"
    assert field(groups[0], "unique_id") == "entity.shop.y"

    warnings = list(field(p, "warnings"))
    assert any("drop_table changes are skipped when selecting" in w for w in warnings), warnings