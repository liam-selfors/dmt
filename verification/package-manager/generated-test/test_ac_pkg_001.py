# hotdocs-criterion: sha256:06696f6030effbc37b28325935798323566c8e44ad85300439ef7b5a5723b88a
import dataclasses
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


def _gen_dir():
    return next(
        p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen"
    )


def _project_config_module():
    base = _gen_dir() / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _make_project(root, dirname, name, packages_text=None):
    project_dir = root / dirname
    project_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n"
    )
    if packages_text is not None:
        (project_dir / "packages.yml").write_text(packages_text)
    pc = _project_config_module()
    return pc.load_project(str(project_dir))


def _kind_text(kind):
    if isinstance(kind, str):
        return kind
    value = getattr(kind, "value", None)
    if isinstance(value, str):
        return value
    name = getattr(kind, "name", None)
    if isinstance(name, str):
        return name.lower()
    return str(kind)


def test_ac_pkg_001_read_packages(tmp_path):
    shop = _make_project(
        tmp_path,
        "shop",
        "shop",
        json.dumps(
            {
                "packages": [
                    {"local": "../dims"},
                    {"git": "https://u:tok@h/x.git", "revision": "v1"},
                ]
            }
        ),
    )
    specs = package_manager.read_packages(shop)
    specs = list(specs)
    assert len(specs) == 2

    first, second = specs
    assert _kind_text(field(first, "kind")) == "local"
    assert field(first, "location") == "../dims"
    assert field(first, "revision") is None
    assert field(first, "subdirectory") is None

    assert _kind_text(field(second, "kind")) == "git"
    assert field(second, "location") == "https://u:tok@h/x.git"
    assert field(second, "revision") == "v1"
    assert field(second, "subdirectory") is None

    # PackageSpec is a frozen dataclass
    assert dataclasses.is_dataclass(first)
    with pytest.raises(dataclasses.FrozenInstanceError):
        first.location = "elsewhere"
    with pytest.raises(dataclasses.FrozenInstanceError):
        second.location = "elsewhere"

    bad_contents = [
        ("both", {"packages": [{"local": "a", "git": "b"}]}),
        ("norev", {"packages": [{"git": "b"}]}),
        ("unknown", {"packages": [{"local": "a", "colour": 1}]}),
        ("notmap", {"packages": ["a"]}),
        ("toplist", [{"local": "a"}]),
    ]
    for dirname, content in bad_contents:
        project = _make_project(tmp_path, dirname, dirname, json.dumps(content))
        with pytest.raises(package_manager.PackageError):
            package_manager.read_packages(project)

    empty = _make_project(tmp_path, "nopkgs", "nopkgs")
    assert list(package_manager.read_packages(empty)) == []