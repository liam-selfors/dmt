# hotdocs-criterion: sha256:7f20590006f9cd747e9b36269dd49c63418bd3cece7bb0a884b31edb320163ba
import dataclasses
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


def test_ac_plan_021_unsupported_type_on_created_tables_collects_plan_error():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    BaseDialect = dialect_core.BaseDialect
    UnsupportedOperation = dialect_core.UnsupportedOperation

    base_caps = BaseDialect().capabilities
    duckdb_caps = dataclasses.replace(base_caps, dialect="duckdb")

    class NoTimeDuckDB(BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = duckdb_caps

        def render_type(self, type_text):
            if str(type_text).strip() == "time":
                raise UnsupportedOperation("no type time")
            return super().render_type(type_text)

    Manifest = manifest_types.Manifest
    Node = manifest_types.Node
    Column = manifest_types.Column

    def entity(name, columns):
        return Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            database=None,
            schema="core",
            source_name=None,
            description="",
            columns=columns,
            original_file_path="models/" + name + ".yml",
        )

    nodes = {
        "entity.shop.a": entity("a", [Column(name="t", type="time")]),
        "entity.shop.b": entity("b", [Column(name="x", type="integer")]),
        "entity.shop.c": entity("c", [Column(name="t", type="time")]),
    }

    manifest = Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )
    catalog = Manifest(
        metadata=manifest_types.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )

    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(manifest, catalog, NoTimeDuckDB())

    messages = list(field(excinfo.value, "messages"))
    assert sorted(messages) == sorted(["core.a: no type time", "core.c: no type time"])