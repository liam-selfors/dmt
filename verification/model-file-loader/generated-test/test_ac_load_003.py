# hotdocs-criterion: sha256:1f4277faa3cba527f339cb0d4bab8545ef9ec70010b9e2fd33a546a3ea1f80d2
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
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _same_path(a, b):
    return os.path.realpath(str(a)) == os.path.realpath(str(b))


def test_ac_load_003_renders_vars_and_wraps_config_error(tmp_path, monkeypatch):
    monkeypatch.delenv("MISSING_X", raising=False)

    project_dir = tmp_path.resolve() / "proj"
    models = project_dir / "models"
    models.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\nvars:\n  prefix: dim\n", encoding="utf-8"
    )
    first_path = models / "first.yml"
    second_path = models / "second.yml"
    first_path.write_text(
        "version: 1\nentities:\n  - name: {{ var(\"prefix\") }}_customer\n",
        encoding="utf-8",
    )
    second_path.write_text(
        "version: 1\nentities:\n  - name: {{ env_var(\"MISSING_X\") }}\n",
        encoding="utf-8",
    )

    project_config = _project_config_module()
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project)
    by_name = {}
    for ref in refs:
        by_name[Path(field(ref, "path")).name] = ref
    assert "first.yml" in by_name and "second.yml" in by_name

    first_ref = by_name["first.yml"]
    second_ref = by_name["second.yml"]

    doc = model_file_loader.load_file(first_ref, project)
    data = field(doc, "data")
    assert data["entities"][0]["name"] == "dim_customer"

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(second_ref, project)
    err = excinfo.value
    assert _same_path(err.path, field(second_ref, "path"))
    assert _same_path(err.path, second_path)
    assert "MISSING_X" in err.message