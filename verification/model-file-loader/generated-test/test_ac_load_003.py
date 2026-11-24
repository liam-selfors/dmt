# hotdocs-criterion: sha256:c5b18bc24fc1eb0ae51cdff0ae95d35030910cacbf72d8d60da6db3b7d3f7998
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import model_file_loader


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_project_config():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _same_path(a, b):
    return os.path.realpath(str(a)) == os.path.realpath(str(b))


def test_ac_load_003_render_vars_and_missing_env_var(tmp_path, monkeypatch):
    monkeypatch.delenv("MISSING_X", raising=False)

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)

    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
        "vars:\n"
        "  prefix: dim\n",
        encoding="utf-8",
    )

    first_file = models_dir / "a_first.yml"
    first_file.write_text(
        "version: 1\nentities:\n  - name: {{ var(\"prefix\") }}_customer\n",
        encoding="utf-8",
    )
    second_file = models_dir / "b_second.yml"
    second_file.write_text(
        "version: 1\nentities:\n  - name: {{ env_var(\"MISSING_X\") }}\n",
        encoding="utf-8",
    )

    project_config = _load_project_config()
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project)
    first_ref = None
    second_ref = None
    for ref in refs:
        ref_path = field(ref, "path")
        if _same_path(ref_path, first_file):
            first_ref = ref
        elif _same_path(ref_path, second_file):
            second_ref = ref
    assert first_ref is not None, "first model file not discovered"
    assert second_ref is not None, "second model file not discovered"

    doc = model_file_loader.load_file(first_ref, project)
    data = field(doc, "data")
    entities = data["entities"]
    assert entities[0]["name"] == "dim_customer"

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(second_ref, project)
    err = excinfo.value
    assert _same_path(err.path, second_file)
    assert "MISSING_X" in err.message