# hotdocs-criterion: sha256:5df590a8609b89b6443e0861b1d8b044bd07bc896f1a30c5813cdd584eb1db12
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
        p
        for p in Path(model_file_loader.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "project-config"
    if (base / "project_config.py").is_file():
        path = base / "project_config.py"
    else:
        path = base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    existing_file = getattr(existing, "__file__", None) if existing else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _minimal_project(directory, name):
    _write(
        directory / "dmt_project.yml",
        "name: " + name + "\n" + "config-version: 1\n",
    )


MODEL_FILE = "version: 1\nentities: []\n"


def _is_under(path, directory):
    real = os.path.realpath(str(path))
    root = os.path.realpath(str(directory))
    return real == root or real.startswith(root + os.sep)


def test_ac_load_002_installed_packages_discovered_and_duplicates_rejected(tmp_path):
    project_dir = tmp_path / "proj"
    packages_dir = project_dir / "dmt_packages"
    core_dir = packages_dir / "core_dims"
    unconfigured_dir = packages_dir / "junk"
    other_dir = packages_dir / "other"

    # Given: minimal project "shop" with models/a.yml
    _minimal_project(project_dir, "shop")
    _write(project_dir / "models" / "a.yml", MODEL_FILE)

    # a minimal project "core_dims" at dmt_packages/core_dims/ with models/date.yml
    _minimal_project(core_dir, "core_dims")
    _write(core_dir / "models" / "date.yml", MODEL_FILE)

    # dmt_packages/junk/ with no dmt_project.yml
    unconfigured_dir.mkdir(parents=True)
    _write(unconfigured_dir / "models" / "stray.yml", MODEL_FILE)

    project_config = _project_config_module()
    project = project_config.load_project(str(project_dir))

    # When: discover is called
    refs = list(model_file_loader.discover(project))

    # Then: the first result ends with a ref of package "core_dims" for models/date.yml
    assert refs, "discover returned no refs"
    last = refs[-1]
    assert field(last, "package") == "core_dims"
    assert field(last, "rel_path") == "models/date.yml"
    assert os.path.realpath(field(last, "path")) == os.path.realpath(
        str(core_dir / "models" / "date.yml")
    )

    # the root project's file is present too
    assert any(
        field(r, "package") == "shop" and field(r, "rel_path") == "models/a.yml"
        for r in refs
    )

    # ... and nothing from junk
    for r in refs:
        assert not _is_under(field(r, "path"), unconfigured_dir)
        assert field(r, "package") in ("shop", "core_dims")
    assert not any(
        os.path.basename(field(r, "path")) == "stray.yml" for r in refs
    )

    # When: again after adding a minimal project "core_dims" at dmt_packages/other/
    _minimal_project(other_dir, "core_dims")
    project_again = project_config.load_project(str(project_dir))

    # Then: the second raises LoadError
    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.discover(project_again)

    # R-LOAD-002: the error names both directories
    text = str(excinfo.value)
    assert "core_dims" in text
    assert "other" in text