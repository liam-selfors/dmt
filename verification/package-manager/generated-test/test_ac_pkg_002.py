# hotdocs-criterion: sha256:cfea90733762282af91681726458dbceaf8835545f74bb5d92b82bf09ff43e99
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


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _minimal_project(directory, name):
    _write(directory / "dmt_project.yml", "name: " + name + "\nconfig-version: 1\n")


def test_ac_pkg_002_local_install_layout_and_missing_project_file(tmp_path):
    project_config = _load_project_config()

    # Project "shop" with a local package "dims"
    shop = tmp_path / "shop"
    _minimal_project(shop, "shop")
    _write(shop / "packages.yml", "packages:\n  - local: vendor/dims_src\n")
    src = shop / "vendor" / "dims_src"
    _minimal_project(src, "dims")
    _write(src / "models" / "d.yml", "entities: []\n")
    _write(src / "target" / "manifest.json", "{}\n")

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

    # Second project pointing at a directory with no dmt_project.yml
    other = tmp_path / "other"
    _minimal_project(other, "other")
    _write(other / "packages.yml", "packages:\n  - local: vendor/nothing\n")
    _write(other / "vendor" / "nothing" / "models" / "x.yml", "entities: []\n")

    other_project = project_config.load_project(str(other))
    with pytest.raises(package_manager.PackageError):
        package_manager.install(other_project)