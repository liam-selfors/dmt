# hotdocs-criterion: sha256:4515d177362c077c3bc50e52620779f07ea83c27cd78ae0648b0c2eebd83ffac
import importlib.util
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
    gen = next(p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _minimal_project(directory, name):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n", encoding="utf-8"
    )


def _packages(directory, locations):
    text = "packages:\n"
    for loc in locations:
        text = text + "  - local: " + loc + "\n"
    (directory / "packages.yml").write_text(text, encoding="utf-8")


def test_recursive_install_each_once(tmp_path):
    pc = _project_config_module()
    shop = tmp_path / "shop"
    _minimal_project(shop, "shop")
    _packages(shop, ["a"])
    a = shop / "a"
    _minimal_project(a, "a")
    _packages(a, ["../b"])
    b = shop / "b"
    _minimal_project(b, "b")

    project = pc.load_project(str(shop))
    installed = package_manager.install(project)

    names = [field(p, "name") for p in installed]
    assert sorted(names) == ["a", "b"]
    assert len(names) == 2

    install_dir = shop / "dmt_packages"
    assert (install_dir / "a").is_dir()
    assert (install_dir / "b").is_dir()
    assert (install_dir / "a" / "dmt_project.yml").is_file()
    assert (install_dir / "b" / "dmt_project.yml").is_file()
    entries = sorted(p.name for p in install_dir.iterdir() if p.is_dir())
    assert entries == ["a", "b"]

    for p in installed:
        assert field(p, "kind") == "local"
        assert field(p, "commit") is None


def test_same_name_different_locations_raises(tmp_path):
    pc = _project_config_module()
    shop = tmp_path / "shop"
    _minimal_project(shop, "shop")
    _packages(shop, ["a", "b_alt"])
    a = shop / "a"
    _minimal_project(a, "a")
    _packages(a, ["../b"])
    b = shop / "b"
    _minimal_project(b, "b")
    b_alt = shop / "b_alt"
    _minimal_project(b_alt, "b")

    project = pc.load_project(str(shop))
    with pytest.raises(package_manager.PackageError) as excinfo:
        package_manager.install(project)

    message = str(excinfo.value)
    assert "b_alt" in message
    b_forms = [
        "../b",
        str(b),
        str(b.resolve()),
        os.path.normpath(str(a / ".." / "b")),
        str(a / ".." / "b"),
    ]
    assert any(form in message for form in b_forms), message