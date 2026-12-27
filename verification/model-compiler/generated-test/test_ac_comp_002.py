# hotdocs-criterion: sha256:dac250ced36928fcb2ea15b320f1c6e1ea52467a063d03dad3aacd6b2cde6a36
import importlib.util
import sys
from pathlib import Path

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _project_config_module():
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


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


def _compile(tmp_path, a_entity, b_entity):
    proj_dir = tmp_path / "shop"
    (proj_dir / "models").mkdir(parents=True)
    (proj_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj_dir / "models" / "a.yml").write_text(_entity_yaml(*a_entity))
    (proj_dir / "models" / "b.yml").write_text(_entity_yaml(*b_entity))

    pc = _project_config_module()
    project = pc.load_project(str(proj_dir))
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return model_compiler.compile_project(project, target)


def _has_e201_at_b(result):
    diags = field(result, "diagnostics")
    return any(
        field(d, "code") == "E201" and field(d, "path") == "models/b.yml"
        for d in diags
    )


def _describe(result):
    return [str(d) for d in field(result, "diagnostics")]


def test_duplicate_entity_same_schema_case_insensitive(tmp_path):
    result = _compile(tmp_path, ("Customer", "core"), ("customer", "core"))
    assert not field(result, "ok"), _describe(result)
    assert _has_e201_at_b(result), _describe(result)


def test_duplicate_entity_different_schema_still_duplicate(tmp_path):
    result = _compile(tmp_path, ("client", "core"), ("Client", "sales"))
    assert not field(result, "ok"), _describe(result)
    assert _has_e201_at_b(result), _describe(result)


def test_distinct_entities_compile_ok(tmp_path):
    result = _compile(tmp_path, ("client", "core"), ("account", "sales"))
    assert field(result, "ok"), _describe(result)
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    keys = set(nodes.keys())
    assert "entity.shop.client" in keys, keys
    assert "entity.shop.account" in keys, keys