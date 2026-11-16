import importlib.util
import os
import sys

import pytest

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = os.path.dirname(os.path.abspath(model_compiler.__file__))
    cur = here
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            raise RuntimeError("no gen directory above model_compiler")
        cur = parent


def _load_module(slug):
    module_name = slug.replace("-", "_")
    base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    pkg = os.path.join(base, module_name, "__init__.py")
    path = flat if os.path.exists(flat) else pkg
    key = "_ac_comp_002_" + module_name
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


def _entity_yaml(name, schema):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: " + name + "\n"
        "    schema: " + schema + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
    )


def _make_project(root, a_entity, b_entity):
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(root, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      schema: main\n"
            "      path: dev.duckdb\n"
        )
    models = os.path.join(root, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "a.yml"), "w") as f:
        f.write(_entity_yaml(*a_entity))
    with open(os.path.join(models, "b.yml"), "w") as f:
        f.write(_entity_yaml(*b_entity))


def _compile(root):
    pc = _load_module("project-config")
    project = pc.load_project(root)
    target = pc.load_target(project, profiles_dir=root)
    return model_compiler.compile_project(project, target)


def _ok(result):
    return field(result, "ok")


def _e201_paths(result):
    return [
        field(d, "path")
        for d in field(result, "diagnostics")
        if field(d, "code") == "E201"
    ]


def _describe(result):
    return [str(d) for d in field(result, "diagnostics")]


def test_case_insensitive_duplicate_same_schema_is_e201(tmp_path):
    root = str(tmp_path / "shop")
    _make_project(root, ("Customer", "core"), ("customer", "core"))
    result = _compile(root)
    assert not _ok(result), _describe(result)
    assert "models/b.yml" in _e201_paths(result), _describe(result)


def test_case_insensitive_duplicate_different_schema_is_e201(tmp_path):
    root = str(tmp_path / "shop")
    _make_project(root, ("client", "core"), ("Client", "sales"))
    result = _compile(root)
    assert not _ok(result), _describe(result)
    assert "models/b.yml" in _e201_paths(result), _describe(result)


def test_distinct_names_compile_ok(tmp_path):
    root = str(tmp_path / "shop")
    _make_project(root, ("client", "core"), ("account", "sales"))
    result = _compile(root)
    assert _ok(result), _describe(result)
    assert _e201_paths(result) == []
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.client" in nodes
    assert "entity.shop.account" in nodes