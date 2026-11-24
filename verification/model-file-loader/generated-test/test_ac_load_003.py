# hotdocs-criterion: sha256:126d88de6054bbd3a310b31214142fdf3f7ec5c00f104b37209026aa725f630f
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import model_file_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _project_config_module():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "project_config")


def _same_path(a, b):
    return os.path.realpath(str(a)) == os.path.realpath(str(b))


def test_ac_load_003_render_var_and_missing_env_var(tmp_path, monkeypatch):
    monkeypatch.delenv("MISSING_X", raising=False)

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)

    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        + "config-version: 1\n"
        + "vars:\n"
        + "  prefix: dim\n",
        encoding="utf-8",
    )

    first_text = "version: 1\nentities:\n  - name: {{ var(\"prefix\") }}_customer\n"
    second_text = "version: 1\nentities:\n  - name: {{ env_var(\"MISSING_X\") }}_thing\n"
    first_path = models_dir / "first.yml"
    second_path = models_dir / "second.yml"
    first_path.write_text(first_text, encoding="utf-8")
    second_path.write_text(second_text, encoding="utf-8")

    project_config = _project_config_module()
    project = project_config.load_project(str(project_dir))
    assert field(project, "vars") == {"prefix": "dim"}

    refs = model_file_loader.discover(project)
    by_name = {}
    for ref in refs:
        by_name[os.path.basename(str(field(ref, "path")))] = ref
    assert "first.yml" in by_name
    assert "second.yml" in by_name
    first_ref = by_name["first.yml"]
    second_ref = by_name["second.yml"]

    doc = model_file_loader.load_file(first_ref, project)
    data = field(doc, "data")
    assert data["entities"][0]["name"] == "dim_customer"

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(second_ref, project)
    err = excinfo.value
    err_path = field(err, "path")
    assert err_path is not None
    assert _same_path(err_path, field(second_ref, "path"))
    assert _same_path(err_path, second_path)
    assert "MISSING_X" in str(field(err, "message"))