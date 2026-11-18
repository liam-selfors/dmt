# hotdocs-criterion: sha256:e79896150d419a7603a0bbd14519d371d59064d7895c6447c0028d7ad1ef1f7c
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


def load_project_config():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _same_path(a, b):
    return os.path.realpath(str(a)) == os.path.realpath(str(b))


def test_ac_load_003_renders_vars_and_wraps_env_var_error(tmp_path, monkeypatch):
    monkeypatch.delenv("MISSING_X", raising=False)

    project_dir = tmp_path.resolve() / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)

    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n" + "vars:\n" + "  prefix: dim\n",
        encoding="utf-8",
    )

    first_path = models_dir / "first.yml"
    first_path.write_text(
        "version: 1\nentities:\n  - name: {{ var(\"prefix\") }}_customer\n",
        encoding="utf-8",
    )
    second_path = models_dir / "second.yml"
    second_path.write_text(
        "version: 1\nentities:\n  - name: {{ env_var(\"MISSING_X\") }}\n",
        encoding="utf-8",
    )

    project_config = load_project_config()
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project)
    first_ref = next(r for r in refs if _same_path(field(r, "path"), first_path))
    second_ref = next(r for r in refs if _same_path(field(r, "path"), second_path))

    doc = model_file_loader.load_file(first_ref, project)
    data = field(doc, "data")
    assert data["entities"][0]["name"] == "dim_customer"

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(second_ref, project)

    err = excinfo.value
    assert err.path is not None
    assert _same_path(err.path, second_path)
    assert "MISSING_X" in err.message
    assert "MISSING_X" in str(err)