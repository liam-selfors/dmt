# hotdocs-criterion: sha256:f25fb8f7cdb68b67fcd51dc87ad3d875372b857d5cf5d427fc48abf2c0c4a8a5
import importlib.util
import os
import sys
from pathlib import Path

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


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


def _compile(tmp_dir, a_entity, b_entity):
    project_dir = Path(tmp_dir)
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + "shop" + "\n" + "config-version: 1\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "a.yml").write_text(_entity_yaml(a_entity[0], a_entity[1]))
    (models / "b.yml").write_text(_entity_yaml(b_entity[0], b_entity[1]))

    project_config = _load_dependency("project-config")
    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    defaults = field(project, "defaults")
    if isinstance(defaults, dict):
        if defaults.get("schema") is None:
            defaults["schema"] = "main"
        if defaults.get("audit_schema") is None:
            defaults["audit_schema"] = "main"
    return model_compiler.compile_project(project, target)


def _e201_paths(result):
    paths = []
    for d in field(result, "diagnostics"):
        if field(d, "code") == "E201":
            paths.append(field(d, "path"))
    return paths


def _diag_text(result):
    return "\n".join(str(d) for d in field(result, "diagnostics"))


def test_case_insensitive_duplicate_in_same_schema(tmp_path):
    result = _compile(tmp_path / "p1", ("Customer", "core"), ("customer", "core"))
    assert field(result, "ok") is False, _diag_text(result)
    assert "models/b.yml" in _e201_paths(result), _diag_text(result)


def test_duplicate_across_schemas_still_e201(tmp_path):
    result = _compile(tmp_path / "p2", ("client", "core"), ("Client", "sales"))
    assert field(result, "ok") is False, _diag_text(result)
    assert "models/b.yml" in _e201_paths(result), _diag_text(result)


def test_distinct_names_compile_ok(tmp_path):
    result = _compile(tmp_path / "p3", ("client", "core"), ("account", "sales"))
    assert field(result, "ok") is True, _diag_text(result)
    assert _e201_paths(result) == []
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.client" in nodes
    assert "entity.shop.account" in nodes