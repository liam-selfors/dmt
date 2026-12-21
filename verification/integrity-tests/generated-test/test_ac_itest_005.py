# hotdocs-criterion: sha256:a9489b660b182d64bfb5bb15ce6e3037aeb290d07bc17a7501b9dda4720a1bc1
import importlib.util
import os
import sys
from pathlib import Path

import integrity_tests


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(integrity_tests.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, nullable):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, columns, foreign_keys):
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
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _fk(name):
    return {
        "name": name,
        "columns": ["x_id"],
        "ref_unique_id": "entity.shop.x",
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "test",
    }


def _build_manifest(manifest_types):
    x = _node("x", [_column("id", "bigint", False)], [])
    a = _node(
        "a",
        [_column("id", "bigint", False), _column("x_id", "bigint", True)],
        [_fk("fk_a_x")],
    )
    b = _node(
        "b",
        [_column("id", "bigint", False), _column("x_id", "bigint", True)],
        [_fk("fk_b_x")],
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.x": x,
            "entity.shop.a": a,
            "entity.shop.b": b,
        },
    }
    return manifest_types.manifest_from_dict(d)


MODES = {
    "entity.shop.x": {},
    "entity.shop.a": {"fk_a_x": "test"},
    "entity.shop.b": {"fk_b_x": "test"},
}


def test_ac_itest_005_select_restricts_tests_to_selected_entities():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")
    manifest = _build_manifest(manifest_types)

    dialect = dialect_core.BaseDialect()
    tests = integrity_tests.build_tests(
        manifest, MODES, dialect, select=["entity.shop.a"]
    )
    names = [field(t, "name") for t in tests]
    assert names == ["foreign_key__a__fk_a_x"]
    assert all(field(t, "unique_id") != "entity.shop.b" for t in tests)
    only = tests[0]
    assert field(only, "unique_id") == "entity.shop.a"
    assert field(only, "kind") == "foreign_key"
    assert field(only, "constraint") == "fk_a_x"
    assert field(only, "mode") == "test"

    dialect_all = dialect_core.BaseDialect()
    all_tests = integrity_tests.build_tests(manifest, MODES, dialect_all, select=None)
    all_names = sorted(field(t, "name") for t in all_tests)
    assert all_names == ["foreign_key__a__fk_a_x", "foreign_key__b__fk_b_x"]
    by_uid = {field(t, "unique_id") for t in all_tests}
    assert by_uid == {"entity.shop.a", "entity.shop.b"}