# hotdocs-criterion: sha256:086cad97f6845f7bbfc2b249a2e03f4770abb8a354f533b42d722098d1a6f647
import dataclasses
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

import package_manager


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
        p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen"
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


def _make_project(root, name, packages_doc=None):
    project_dir = root / name
    project_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n"
    )
    if packages_doc is not None:
        # JSON is valid YAML; avoids importing a YAML library.
        (project_dir / "packages.yml").write_text(json.dumps(packages_doc) + "\n")
    pc = _project_config_module()
    return pc.load_project(str(project_dir))


def test_ac_pkg_001_read_packages(tmp_path):
    shop = _make_project(
        tmp_path,
        "shop",
        {
            "packages": [
                {"local": "../dims"},
                {"git": "https://u:tok@h/x.git", "revision": "v1"},
            ]
        },
    )
    specs = package_manager.read_packages(shop)
    assert len(specs) == 2

    first, second = specs[0], specs[1]
    assert field(first, "kind") == "local"
    assert field(first, "location") == "../dims"
    assert field(first, "revision") is None
    assert field(first, "subdirectory") is None

    assert field(second, "kind") == "git"
    assert field(second, "location") == "https://u:tok@h/x.git"
    assert field(second, "revision") == "v1"
    assert field(second, "subdirectory") is None

    # PackageSpec is a frozen dataclass.
    assert dataclasses.is_dataclass(first)
    assert [f.name for f in dataclasses.fields(first)] == [
        "kind",
        "location",
        "revision",
        "subdirectory",
    ]
    with pytest.raises(dataclasses.FrozenInstanceError):
        first.location = "elsewhere"
    with pytest.raises(dataclasses.FrozenInstanceError):
        second.location = "elsewhere"

    bad_docs = [
        ("both_keys", {"packages": [{"local": "a", "git": "b"}]}),
        ("git_no_revision", {"packages": [{"git": "b"}]}),
        ("unknown_key", {"packages": [{"local": "a", "colour": 1}]}),
        ("non_mapping_entry", {"packages": ["a"]}),
        ("top_level_list", [{"local": "a"}]),
    ]
    for name, doc in bad_docs:
        project = _make_project(tmp_path, name, doc)
        with pytest.raises(package_manager.PackageError):
            package_manager.read_packages(project)

    empty = _make_project(tmp_path, "nopkgs")
    assert not (Path(field(empty, "project_dir")) / "packages.yml").exists()
    assert package_manager.read_packages(empty) == []