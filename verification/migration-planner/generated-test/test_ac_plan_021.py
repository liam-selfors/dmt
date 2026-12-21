# hotdocs-criterion: sha256:2b90f50031855b159a923c7dedad3b5e56f66572605dd5395578d0a71ae613ff
import importlib.util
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_text):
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
        "meta": {},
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


def test_ac_plan_021_unsupported_type_on_created_tables_collected_into_plan_error():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    UnsupportedOperation = dialect_core.UnsupportedOperation

    class NoTimeDialect(dialect_core.BaseDialect):
        def render_type(self, type_text):
            if str(type_text).strip() == "time":
                raise UnsupportedOperation("no type time")
            return super().render_type(type_text)

    dialect = NoTimeDialect()

    nodes = {
        "entity.shop.a": _entity(
            "a", [_column("id", "integer"), _column("t", "time")]
        ),
        "entity.shop.b": _entity("b", [_column("id", "integer")]),
        "entity.shop.c": _entity(
            "c", [_column("id", "integer"), _column("t", "time")]
        ),
    }
    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": nodes,
        }
    )
    catalog = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": None,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )

    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(manifest, catalog, dialect)

    messages = list(field(excinfo.value, "messages"))
    assert sorted(messages) == sorted(["core.a: no type time", "core.c: no type time"])