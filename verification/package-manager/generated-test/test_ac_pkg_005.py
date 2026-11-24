# hotdocs-criterion: sha256:b5938a226e07b218f0f207a4f9ca20ef973fa8af9ac891ca7318d966047f2c8f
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
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _write_project(directory, name, local_packages=None):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n", encoding="utf-8"
    )
    if local_packages:
        text = "packages:\n"
        for loc in local_packages:
            text = text + "  - local: " + loc + "\n"
        (directory / "packages.yml").write_text(text, encoding="utf-8")


def _build_base(root, shop_packages):
    _write_project(root / "shop", "shop", shop_packages)
    _write_project(root / "a", "a", ["../bee"])
    _write_project(root / "bee", "b")
    return root / "shop"


def test_ac_pkg_005_recursive_install_and_name_conflict(tmp_path):
    project_config = _project_config()

    # Main case: shop -> a -> b (b's location relative to a)
    root = tmp_path / "main"
    shop_dir = _build_base(root, ["../a"])
    project = project_config.load_project(str(shop_dir))

    installed = package_manager.install(project)
    names = [field(p, "name") for p in installed]
    assert sorted(names) == ["a", "b"]
    assert names.count("a") == 1
    assert names.count("b") == 1

    install_dir = shop_dir / "dmt_packages"
    assert (install_dir / "a").exists()
    assert (install_dir / "b").exists()
    assert (install_dir / "b" / "dmt_project.yml").exists()

    # Variant: shop also lists another directory whose project is named "b"
    vroot = tmp_path / "variant"
    vshop_dir = _build_base(vroot, ["../a", "../other"])
    _write_project(vroot / "other", "b")
    vproject = project_config.load_project(str(vshop_dir))

    with pytest.raises(package_manager.PackageError) as excinfo:
        package_manager.install(vproject)

    message = str(excinfo.value)

    def mentions(directory, as_written):
        candidates = {
            as_written,
            str(directory),
            str(directory.resolve()),
            os.path.realpath(str(directory)),
        }
        return any(c in message for c in candidates)

    assert mentions(vroot / "bee", "../bee"), message
    assert mentions(vroot / "other", "../other"), message