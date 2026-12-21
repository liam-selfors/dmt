# hotdocs-criterion: sha256:728e40094696cc7cd40c0573c631523e4146661920aa80ac26cc582a39f3b1c5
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


def _load_project_config():
    gen = next(
        p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen"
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


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_pkg_006_failed_install_keeps_previous_dir_and_clean_is_idempotent(tmp_path):
    project_config = _load_project_config()

    # A local package named "dims", in a directory also named "dims".
    pkg_dir = tmp_path / "dims"
    _write(pkg_dir / "dmt_project.yml", "name: dims\nconfig-version: 1\n")
    (pkg_dir / "models").mkdir(parents=True, exist_ok=True)

    # A minimal project "shop" declaring the local package.
    project_dir = tmp_path / "shop"
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        project_dir / "packages.yml",
        "packages:\n  - local: " + "../dims" + "\n",
    )

    project = project_config.load_project(str(project_dir))

    installed = package_manager.install(project)
    names = [field(p, "name") for p in installed]
    assert "dims" in names

    install_dir = project_dir / "dmt_packages"
    dims_dir = install_dir / "dims"
    assert dims_dir.exists()

    # packages.yml now lists a local path that does not exist.
    _write(
        project_dir / "packages.yml",
        "packages:\n  - local: " + "../does_not_exist_pkg" + "\n",
    )
    assert not (tmp_path / "does_not_exist_pkg").exists()

    project = project_config.load_project(str(project_dir))

    with pytest.raises(package_manager.PackageError):
        package_manager.install(project)

    # The failure leaves the previous install directory unchanged.
    assert dims_dir.exists()
    assert (dims_dir / "dmt_project.yml").is_file()

    # First clean removes the install directory.
    package_manager.clean(project)
    assert not install_dir.exists()

    # Second clean does nothing and raises nothing.
    package_manager.clean(project)
    assert not install_dir.exists()
    assert project_dir.is_dir()