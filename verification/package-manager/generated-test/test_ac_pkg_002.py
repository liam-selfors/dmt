# hotdocs-criterion: sha256:c576300471758097083af8a3ab5ac5653896d4d6ff1c5776ba96ed95dfee8383
import importlib.util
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
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


def _write_minimal_project(directory, name):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(
        "name: " + name + "\nconfig-version: 1\n", encoding="utf-8"
    )


def test_ac_pkg_002_local_install_and_missing_project_file(tmp_path):
    project_config = _project_config_module()

    # First project: "shop" with a local package "dims".
    shop = tmp_path / "shop"
    _write_minimal_project(shop, "shop")
    (shop / "packages.yml").write_text(
        "packages:\n  - local: vendor/dims_src\n", encoding="utf-8"
    )
    dims_src = shop / "vendor" / "dims_src"
    _write_minimal_project(dims_src, "dims")
    (dims_src / "models").mkdir(parents=True)
    (dims_src / "models" / "d.yml").write_text("entities: []\n", encoding="utf-8")
    (dims_src / "target").mkdir()
    (dims_src / "target" / "manifest.json").write_text("{}\n", encoding="utf-8")

    project = project_config.load_project(str(shop))
    result = package_manager.install(project)

    installed_root = shop / "dmt_packages" / "dims"
    assert (installed_root / "models" / "d.yml").is_file()
    assert not (installed_root / "target").exists()

    result = list(result)
    assert len(result) == 1
    pkg = result[0]
    assert field(pkg, "name") == "dims"
    assert field(pkg, "kind") == "local"
    assert field(pkg, "commit") is None

    # Second project: package location has no dmt_project.yml.
    other = tmp_path / "other"
    _write_minimal_project(other, "other")
    (other / "packages.yml").write_text(
        "packages:\n  - local: vendor/nothing_here\n", encoding="utf-8"
    )
    empty_src = other / "vendor" / "nothing_here"
    (empty_src / "models").mkdir(parents=True)
    (empty_src / "models" / "x.yml").write_text("entities: []\n", encoding="utf-8")

    other_project = project_config.load_project(str(other))
    with pytest.raises(package_manager.PackageError):
        package_manager.install(other_project)