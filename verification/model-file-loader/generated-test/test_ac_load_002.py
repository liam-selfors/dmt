import importlib.util
import os
import sys
import uuid

import pytest

import model_file_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = os.path.abspath(model_file_loader.__file__)
    cur = os.path.dirname(here)
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            raise RuntimeError("no directory named 'gen' above module under test")
        cur = parent


def _load_module_from_path(module_name, path, package=False):
    unique = "%s_%s" % (module_name, uuid.uuid4().hex)
    if package:
        spec = importlib.util.spec_from_file_location(
            unique, path, submodule_search_locations=[os.path.dirname(path)]
        )
    else:
        spec = importlib.util.spec_from_file_location(unique, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique] = module
    spec.loader.exec_module(module)
    return module


def _load_project_config():
    base = os.path.join(_tool_root(), "gen", "project-config")
    flat = os.path.join(base, "project_config.py")
    if os.path.isfile(flat):
        return _load_module_from_path("project_config", flat)
    pkg = os.path.join(base, "project_config", "__init__.py")
    return _load_module_from_path("project_config", pkg, package=True)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _minimal_project(dir_path, name):
    _write(
        os.path.join(dir_path, "dmt_project.yml"),
        "name: %s\nconfig-version: 1\n" % name,
    )


MODEL_TEXT = "version: 1\nentities: []\n"


def test_ac_load_002_installed_packages_discovery_and_duplicate_names(tmp_path):
    project_config = _load_project_config()

    proj = tmp_path / "shop"
    proj_dir = str(proj)
    _minimal_project(proj_dir, "shop")
    _write(os.path.join(proj_dir, "models", "a.yml"), MODEL_TEXT)

    core_dir = os.path.join(proj_dir, "dmt_packages", "core_dims")
    _minimal_project(core_dir, "core_dims")
    _write(os.path.join(core_dir, "models", "date.yml"), MODEL_TEXT)

    junk_dir = os.path.join(proj_dir, "dmt_packages", "junk")
    os.makedirs(junk_dir, exist_ok=True)
    _write(os.path.join(junk_dir, "models", "j.yml"), MODEL_TEXT)

    project = project_config.load_project(proj_dir)

    refs = model_file_loader.discover(project)
    refs = list(refs)
    assert refs, "discover returned no refs"

    last = refs[-1]
    assert field(last, "package") == "core_dims"
    assert field(last, "rel_path") == "models/date.yml"

    junk_abs = os.path.realpath(junk_dir)
    for ref in refs:
        path = os.path.realpath(field(ref, "path"))
        assert not path.startswith(junk_abs + os.sep), ref
        assert field(ref, "package") != "junk", ref

    # Add a second package with the same name "core_dims" under dmt_packages/other/
    other_dir = os.path.join(proj_dir, "dmt_packages", "other")
    _minimal_project(other_dir, "core_dims")

    with pytest.raises(model_file_loader.LoadError):
        model_file_loader.discover(project)