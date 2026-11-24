# hotdocs-criterion: sha256:811baa97b44c4fbf764ea42c860cb5531ad167d973259343d4cb8faf6625a12c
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


def _load_project_config():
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
        "name: " + name + "\n" + "config-version: 1\n", encoding="utf-8"
    )
    (directory / "models").mkdir(exist_ok=True)


def test_ac_pkg_006_failed_install_keeps_previous_and_clean_is_idempotent(tmp_path):
    project_config = _load_project_config()

    proj = tmp_path / "proj"
    _write_minimal_project(proj, "shop")

    dims_dir = proj / "local_pkgs" / "dims"
    _write_minimal_project(dims_dir, "dims")

    packages_yml = proj / "packages.yml"
    packages_yml.write_text(
        "packages:\n" + "  - local: " + "local_pkgs/dims" + "\n", encoding="utf-8"
    )

    project = project_config.load_project(str(proj))
    installed = package_manager.install(project)
    names = [field(p, "name") for p in installed]
    assert "dims" in names

    install_dir = proj / "dmt_packages"
    dims_installed = install_dir / "dims"
    assert dims_installed.exists()

    # Change packages.yml to list a missing local path.
    packages_yml.write_text(
        "packages:\n" + "  - local: " + "does_not_exist/nowhere" + "\n", encoding="utf-8"
    )
    project = project_config.load_project(str(proj))

    with pytest.raises(package_manager.PackageError):
        package_manager.install(project)

    assert dims_installed.exists()

    package_manager.clean(project)
    assert not install_dir.exists()

    # Second clean raises nothing.
    package_manager.clean(project)
    assert not install_dir.exists()