# hotdocs-criterion: sha256:4bbf3b894cb50cf6f4da253879ed66763983d5ec55c02c86f19ca1e876d57155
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


def _load_project_config_module():
    gen = next(
        p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _write_minimal_project(directory, name):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n", encoding="utf-8"
    )


def test_ac_pkg_006_install_atomic_and_clean_idempotent(tmp_path):
    project_config = _load_project_config_module()

    # A local package "dims" next to the project.
    dims_src = tmp_path / "dims"
    _write_minimal_project(dims_src, "dims")
    (dims_src / "models").mkdir()

    # The project itself.
    proj = tmp_path / "proj"
    _write_minimal_project(proj, "shop")
    (proj / "models").mkdir()
    packages_yml = proj / "packages.yml"
    packages_yml.write_text(
        "packages:\n" + "  - local: " + "../dims" + "\n", encoding="utf-8"
    )

    project = project_config.load_project(str(proj))

    installed = package_manager.install(project)
    names = [field(p, "name") for p in installed]
    assert "dims" in names

    install_dir = proj / "dmt_packages"
    dims_dir = install_dir / "dims"
    assert dims_dir.is_dir()

    # Change packages.yml to list a missing local path.
    packages_yml.write_text(
        "packages:\n" + "  - local: " + "../does_not_exist_pkg" + "\n",
        encoding="utf-8",
    )
    project = project_config.load_project(str(proj))

    with pytest.raises(package_manager.PackageError):
        package_manager.install(project)

    # A failure leaves the previous directory unchanged.
    assert dims_dir.is_dir()

    # First clean removes the install directory.
    package_manager.clean(project)
    assert not install_dir.exists()

    # Second clean does nothing and raises nothing.
    result = package_manager.clean(project)
    assert result is None
    assert not install_dir.exists()