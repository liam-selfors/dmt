# hotdocs-criterion: sha256:9dd4f4bb975f79370d054f03eb584bc7d77ac9cb9d985e55edec80b6c6461d08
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat.resolve(), module_name
    return (base / module_name / "__init__.py").resolve(), module_name


def _load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _entity(mt, name, columns):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=columns,
        primary_key=None,
        original_file_path="models/" + name + ".yml",
    )


def test_ac_plan_021_unsupported_type_per_created_table():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    class NoTimeDialect(dc.BaseDialect):
        def render_type(self, type_text):
            if str(type_text).strip() == "time":
                raise dc.UnsupportedOperation("no type time")
            return super().render_type(type_text)

    dialect = NoTimeDialect()

    a = _entity(
        mt,
        "a",
        [
            mt.Column(name="id", type="integer"),
            mt.Column(name="at", type="time"),
        ],
    )
    b = _entity(mt, "b", [mt.Column(name="id", type="integer")])
    c = _entity(
        mt,
        "c",
        [
            mt.Column(name="id", type="integer"),
            mt.Column(name="at", type="time"),
        ],
    )

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={a.unique_id: a, b.unique_id: b, c.unique_id: c},
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )

    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(manifest, catalog, dialect)

    messages = list(field(excinfo.value, "messages"))
    assert sorted(messages) == sorted(["core.a: no type time", "core.c: no type time"])