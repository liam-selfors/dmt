# hotdocs-criterion: sha256:02e789baa2e499b8414e494aa4083af2501fa9469cd17ac398ab3da94d6b3a7a
import importlib.util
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


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _minimal_project(directory, name):
    _write(directory / "dmt_project.yml", "name: " + name + "\nconfig-version: 1\n")


MODEL_TEXT = "version: 1\nentities: []\n"


def test_ac_load_002_installed_packages(tmp_path):
    project_config = _load_project_config()

    proj = tmp_path / "proj"
    _minimal_project(proj, "shop")
    _write(proj / "models" / "a.yml", MODEL_TEXT)

    core = proj / "dmt_packages" / "core_dims"
    _minimal_project(core, "core_dims")
    _write(core / "models" / "date.yml", MODEL_TEXT)

    junk = proj / "dmt_packages" / "junk"
    _write(junk / "models" / "junk.yml", MODEL_TEXT)

    project = project_config.load_project(str(proj))

    refs = model_file_loader.discover(project)
    assert len(refs) >= 1
    last = refs[-1]
    assert field(last, "package") == "core_dims"
    assert field(last, "rel_path") == "models/date.yml"

    for ref in refs:
        ref_path = Path(field(ref, "path")).resolve()
        assert junk.resolve() not in ref_path.parents
        assert field(ref, "package") != "junk"

    other = proj / "dmt_packages" / "other"
    _minimal_project(other, "core_dims")

    project2 = project_config.load_project(str(proj))
    with pytest.raises(model_file_loader.LoadError):
        model_file_loader.discover(project2)