# hotdocs-criterion: sha256:2779f3a170fa3b9f09f19d088d50c7d6bfc2d076171bc0a4f74581b531a30868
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


def _load_project_config_module():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _write_minimal_project(directory, name):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n"
    )


def _write_model(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("version: 1\n" + "entities: []\n")


def test_ac_load_002_installed_packages_discovery(tmp_path):
    proj = tmp_path / "shop"
    _write_minimal_project(proj, "shop")
    _write_model(proj / "models" / "a.yml")

    core = proj / "dmt_packages" / "core_dims"
    _write_minimal_project(core, "core_dims")
    _write_model(core / "models" / "date.yml")

    junk = proj / "dmt_packages" / "junk"
    junk.mkdir(parents=True, exist_ok=True)
    # A model-looking file inside junk, which must not be discovered.
    _write_model(junk / "models" / "junk.yml")

    project_config = _load_project_config_module()
    project = project_config.load_project(str(proj))

    refs = model_file_loader.discover(project)
    refs = list(refs)
    assert refs, "discover returned no refs"

    last = refs[-1]
    assert field(last, "package") == "core_dims"
    assert field(last, "rel_path") == "models/date.yml"

    for ref in refs:
        ref_path = str(field(ref, "path")).replace("\\", "/")
        assert "/dmt_packages/junk/" not in ref_path
        assert field(ref, "package") != "junk"

    other = proj / "dmt_packages" / "other"
    _write_minimal_project(other, "core_dims")

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.discover(project)

    text = str(excinfo.value)
    assert "other" in text
    assert "core_dims" in text