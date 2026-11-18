# hotdocs-criterion: sha256:f990d193f00d140a04110299e411e8c2a532f2860fbeb8137868048dcc181fd3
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


def _load_project_config():
    gen = next(p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_install_failure_keeps_previous_dir_and_clean_is_idempotent(tmp_path):
    project_config = _load_project_config()

    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )

    # A local package named "dims".
    dims_src = project_dir / "local_pkgs" / "dims"
    dims_src.mkdir(parents=True)
    (dims_src / "dmt_project.yml").write_text(
        "name: dims\nconfig-version: 1\n", encoding="utf-8"
    )
    (dims_src / "models").mkdir()

    (project_dir / "packages.yml").write_text(
        "packages:\n  - local: local_pkgs/dims\n", encoding="utf-8"
    )

    project = project_config.load_project(str(project_dir))

    installed = package_manager.install(project)
    install_dir = project_dir / "dmt_packages"
    dims_installed = install_dir / "dims"
    assert dims_installed.exists()
    assert any(field(p, "name") == "dims" for p in installed)

    # Now packages.yml lists a missing local path.
    (project_dir / "packages.yml").write_text(
        "packages:\n  - local: local_pkgs/does_not_exist\n", encoding="utf-8"
    )
    project = project_config.load_project(str(project_dir))

    with pytest.raises(package_manager.PackageError):
        package_manager.install(project)

    # Failure leaves the previous install directory unchanged.
    assert dims_installed.exists()

    # First clean removes the install directory.
    package_manager.clean(project)
    assert not install_dir.exists()

    # Second clean does nothing and raises nothing.
    package_manager.clean(project)
    assert not install_dir.exists()