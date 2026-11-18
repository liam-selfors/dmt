# hotdocs-criterion: sha256:cd3ab0f28f7e30a901c64cabb50c78ca6c037a374ebb9afe5b8f34c8d4919531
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
        "name: " + name + "\nconfig-version: 1\n", encoding="utf-8"
    )


def test_install_local_package_and_missing_project_file(tmp_path):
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
    (dims_src / "target").mkdir(parents=True)
    (dims_src / "target" / "manifest.json").write_text("{}\n", encoding="utf-8")

    project = project_config.load_project(str(shop))
    result = package_manager.install(project)

    installed_dir = shop / "dmt_packages" / "dims"
    assert (installed_dir / "models" / "d.yml").is_file()
    assert not (installed_dir / "target").exists()

    result = list(result)
    assert len(result) == 1
    pkg = result[0]
    assert field(pkg, "name") == "dims"
    assert field(pkg, "kind") == "local"
    assert field(pkg, "commit") is None

    # Second project: package source directory without dmt_project.yml.
    other = tmp_path / "other"
    _write_minimal_project(other, "other")
    (other / "packages.yml").write_text(
        "packages:\n  - local: vendor/nope\n", encoding="utf-8"
    )
    nope = other / "vendor" / "nope"
    (nope / "models").mkdir(parents=True)
    (nope / "models" / "x.yml").write_text("entities: []\n", encoding="utf-8")

    other_project = project_config.load_project(str(other))
    with pytest.raises(package_manager.PackageError) as excinfo:
        package_manager.install(other_project)
    assert "nope" in str(excinfo.value)