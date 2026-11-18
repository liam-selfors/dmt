# hotdocs-criterion: sha256:9cd5ef6d414922bea79728440bb6c1619910a214e73f8ad4c30ab86d38aaebe2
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


def _project_config():
    gen = next(p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    path = base / "project_config.py" if (base / "project_config.py").is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _minimal(directory, name, packages_lines=None):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text("name: " + name + "\nconfig-version: 1\n")
    if packages_lines is not None:
        text = "packages:\n"
        for loc in packages_lines:
            text = text + "  - local: " + loc + "\n"
        (directory / "packages.yml").write_text(text)


def test_recursive_install_installs_a_and_b(tmp_path):
    pc = _project_config()
    shop = tmp_path / "shop"
    _minimal(shop, "shop", ["../a"])
    _minimal(tmp_path / "a", "a", ["../b"])
    _minimal(tmp_path / "b", "b")

    project = pc.load_project(str(shop))
    installed = package_manager.install(project)

    names = [field(p, "name") for p in installed]
    assert sorted(names) == ["a", "b"]
    assert len(names) == len(set(names))

    pkgs = shop / "dmt_packages"
    assert pkgs.is_dir()
    entries = sorted(os.listdir(str(pkgs)))
    assert "a" in entries
    assert "b" in entries
    assert (pkgs / "a" / "dmt_project.yml").is_file()
    assert (pkgs / "b" / "dmt_project.yml").is_file()


def test_same_name_different_locations_raises(tmp_path):
    pc = _project_config()
    shop = tmp_path / "shop"
    _minimal(shop, "shop", ["../a", "../otherb"])
    _minimal(tmp_path / "a", "a", ["../b"])
    _minimal(tmp_path / "b", "b")
    _minimal(tmp_path / "otherb", "b")

    project = pc.load_project(str(shop))
    with pytest.raises(package_manager.PackageError) as excinfo:
        package_manager.install(project)

    msg = str(excinfo.value)
    assert "otherb" in msg
    b_candidates = [
        "../b",
        str(tmp_path / "b"),
        str((tmp_path / "b").resolve()),
        str(tmp_path / "a" / ".." / "b"),
    ]
    assert any(c in msg for c in b_candidates), msg