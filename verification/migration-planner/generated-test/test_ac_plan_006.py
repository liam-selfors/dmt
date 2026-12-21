# hotdocs-criterion: sha256:6c0d2ba1223d2178c90d07f65c8380d0bc211cb8aa3781952702527f83705f29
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
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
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
    return mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def test_ac_plan_006_select_skips_drop_table_and_warns():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    manifest = _manifest(
        mt,
        "shop",
        [
            _entity(
                "y",
                [_column("id", "bigint"), _column("name", "string")],
            )
        ],
    )
    previous = _manifest(
        mt,
        "shop",
        [
            _entity("x", [_column("id", "bigint")]),
            _entity("y", [_column("id", "bigint")]),
        ],
    )
    catalog = _manifest(
        mt,
        None,
        [
            _table("x", [_column("id", "bigint", "BIGINT")]),
            _table("y", [_column("id", "bigint", "BIGINT")]),
        ],
    )

    dialect = dc.BaseDialect()

    p = migration_planner.plan(
        manifest,
        catalog,
        dialect,
        previous=previous,
        select=["entity.shop.y"],
    )

    steps = list(field(p, "steps"))
    assert steps, "expected at least one step (add_column on core.y)"
    for step in steps:
        assert field(step, "kind") == "add_column", step
        assert field(step, "unique_id") == "entity.shop.y", step
        assert field(step, "relation_key") == "core.y", step
        assert field(step, "kind") != "drop_table"

    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1
    assert field(groups[0], "kind") == "add_column"
    assert field(groups[0], "unique_id") == "entity.shop.y"

    warnings = list(field(p, "warnings"))
    assert any(
        "drop_table changes are skipped when selecting" in w for w in warnings
    ), warnings