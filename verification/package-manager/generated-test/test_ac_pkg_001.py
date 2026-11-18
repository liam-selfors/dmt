# hotdocs-criterion: sha256:465cde860c7b494f6ed71efc4987e14583a6ddefb8e056c308325ae5a02771b0
import importlib.util
import json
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
    return load_module(str(path), "project_config")


def _make_project(root, name, packages_obj):
    proj = root / name
    proj.mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n", encoding="utf-8"
    )
    if packages_obj is not None:
        (proj / "packages.yml").write_text(json.dumps(packages_obj) + "\n", encoding="utf-8")
    pc = _project_config_module()
    return pc.load_project(str(proj))


def test_read_packages_valid_project(tmp_path):
    project = _make_project(
        tmp_path,
        "shop",
        {
            "packages": [
                {"local": "../dims"},
                {"git": "https://u:tok@h/x.git", "revision": "v1"},
            ]
        },
    )
    specs = package_manager.read_packages(project)
    assert len(specs) == 2

    first, second = specs
    assert field(first, "kind") == "local"
    assert field(first, "location") == "../dims"
    assert field(first, "revision") is None
    assert field(first, "subdirectory") is None

    assert field(second, "kind") == "git"
    assert field(second, "location") == "https://u:tok@h/x.git"
    assert field(second, "revision") == "v1"
    assert field(second, "subdirectory") is None


@pytest.mark.parametrize(
    "name, packages_obj",
    [
        ("both", {"packages": [{"local": "a", "git": "b"}]}),
        ("norev", {"packages": [{"git": "b"}]}),
        ("unknown", {"packages": [{"local": "a", "colour": 1}]}),
        ("toplist", [{"local": "a"}]),
    ],
)
def test_read_packages_invalid_raises(tmp_path, name, packages_obj):
    project = _make_project(tmp_path, name, packages_obj)
    with pytest.raises(package_manager.PackageError) as excinfo:
        package_manager.read_packages(project)
    assert "packages.yml" in str(excinfo.value)


def test_read_packages_without_file_returns_empty(tmp_path):
    project = _make_project(tmp_path, "nopkgs", None)
    assert package_manager.read_packages(project) == []