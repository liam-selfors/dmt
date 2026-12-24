# hotdocs-criterion: sha256:69f7381ea8a739819e7b34a0a92293dc3a63fedebc445696ea00737bb78c66cd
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


def _project_config_module():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _minimal_project(directory, name):
    _write(directory / "dmt_project.yml", "name: " + name + "\nconfig-version: 1\n")


MODEL_TEXT = "version: 1\nentities: []\n"


def test_ac_load_002_installed_packages_discovery_and_duplicate_names(tmp_path):
    project_config = _project_config_module()

    proj = tmp_path / "proj"
    _minimal_project(proj, "shop")
    _write(proj / "models" / "a.yml", MODEL_TEXT)

    pkgs = proj / "dmt_packages"
    _minimal_project(pkgs / "core_dims", "core_dims")
    _write(pkgs / "core_dims" / "models" / "date.yml", MODEL_TEXT)

    junk = pkgs / "junk"
    junk.mkdir(parents=True)
    _write(junk / "models" / "stray.yml", MODEL_TEXT)

    project = project_config.load_project(str(proj))

    refs = model_file_loader.discover(project)
    assert isinstance(refs, list)
    assert len(refs) >= 1

    last = refs[-1]
    assert field(last, "package") == "core_dims"
    assert field(last, "rel_path") == "models/date.yml"

    junk_resolved = str(junk.resolve())
    for ref in refs:
        assert field(ref, "package") != "junk"
        ref_path = str(Path(field(ref, "path")).resolve())
        assert not (
            ref_path == junk_resolved or ref_path.startswith(junk_resolved + os.sep)
        )

    # Second call: a second package named "core_dims" in another directory.
    _minimal_project(pkgs / "other", "core_dims")

    with pytest.raises(model_file_loader.LoadError):
        model_file_loader.discover(project)