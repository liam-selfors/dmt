# hotdocs-criterion: sha256:a1b866c8e50953e7c22c94295028287d2c49aa06de4242d9813509e1a3a5f1d8
import importlib.util
import os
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
    if (base / "project_config.py").is_file():
        path = base / "project_config.py"
    else:
        path = base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(pc, project_dir, models):
    return pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir),
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
            "constraint_validation": "immediate",
        },
        models=models,
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _make_target(pc, project_dir):
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": os.path.join(str(project_dir), "dev.duckdb")},
    )


def _entity_yaml(name):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: " + name + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "    primary_key: [id]\n"
    )


def _diag_text(result):
    return "; ".join(str(d) for d in (field(result, "diagnostics") or []))


def test_null_folder_configs_count_as_not_given(tmp_path):
    pc = _project_config_module()
    project_dir = tmp_path / "proj"
    _write(
        project_dir / "dmt_project.yml",
        "name: shop\n"
        "config-version: 1\n"
        "models:\n"
        "  shop:\n"
        "    +enabled:\n"
        "    +schema:\n"
        "    +enforcement:\n",
    )
    _write(project_dir / "models" / "t.yml", _entity_yaml("t"))

    models = {"shop": {"+enabled": None, "+schema": None, "+enforcement": None}}
    project = _make_project(pc, project_dir, models)
    target = _make_target(pc, project_dir)

    result = model_compiler.compile_project(project, target)

    assert field(result, "ok") is True, _diag_text(result)
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.t" in nodes, list(nodes)
    node = nodes["entity.shop.t"]
    assert field(node, "schema") == "main"
    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "enforcement") == "auto"


def test_folder_enabled_zero_disables_entities(tmp_path):
    pc = _project_config_module()
    project_dir = tmp_path / "proj"
    _write(
        project_dir / "dmt_project.yml",
        "name: shop\n"
        "config-version: 1\n"
        "models:\n"
        "  shop:\n"
        "    legacy:\n"
        "      +enabled: 0\n",
    )
    _write(project_dir / "models" / "legacy" / "old.yml", _entity_yaml("old_thing"))
    _write(project_dir / "models" / "kept.yml", _entity_yaml("kept"))

    models = {"shop": {"legacy": {"+enabled": 0}}}
    project = _make_project(pc, project_dir, models)
    target = _make_target(pc, project_dir)

    result = model_compiler.compile_project(project, target)

    assert field(result, "ok") is True, _diag_text(result)
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert set(nodes.keys()) == {"entity.shop.kept"}