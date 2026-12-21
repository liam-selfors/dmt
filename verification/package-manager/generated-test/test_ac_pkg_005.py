# hotdocs-criterion: sha256:868f3f7065b040255baf8d1d8a16ad1a16351611aa62e321f468d9d945292821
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
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _write_minimal(project_dir, name):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + name + "\nconfig-version: 1\n"
    )


def _write_packages(project_dir, locals_):
    text = "packages:\n"
    for loc in locals_:
        text += "  - local: " + loc + "\n"
    (project_dir / "packages.yml").write_text(text)


def _build_base(root):
    shop = root / "shop"
    _write_minimal(shop, "shop")
    a_dir = shop / "a"
    _write_minimal(a_dir, "a")
    _write_packages(a_dir, ["../b"])
    b_dir = shop / "b"
    _write_minimal(b_dir, "b")
    return shop, a_dir, b_dir


def test_ac_pkg_005_recursive_install(tmp_path):
    pc = _project_config_module()
    shop, a_dir, b_dir = _build_base(tmp_path / "main")
    _write_packages(shop, ["a"])

    project = pc.load_project(str(shop))
    installed = package_manager.install(project)

    names = [field(p, "name") for p in installed]
    assert sorted(names) == ["a", "b"], names
    assert names.count("a") == 1
    assert names.count("b") == 1

    install_dir = shop / "dmt_packages"
    assert install_dir.is_dir()
    assert (install_dir / "a").exists()
    assert (install_dir / "b").exists()
    assert (install_dir / "a" / "dmt_project.yml").is_file()
    assert (install_dir / "b" / "dmt_project.yml").is_file()


def test_ac_pkg_005_conflicting_names_raise(tmp_path):
    pc = _project_config_module()
    shop, a_dir, b_dir = _build_base(tmp_path / "variant")
    vendor_b = shop / "vendor" / "b"
    _write_minimal(vendor_b, "b")
    _write_packages(shop, ["a", "vendor/b"])

    project = pc.load_project(str(shop))
    with pytest.raises(package_manager.PackageError) as excinfo:
        package_manager.install(project)

    message = str(excinfo.value)

    # The alternate location must be named.
    assert "vendor" in message, message

    # The original b location must also be named (independently of the vendor one).
    remainder = message
    vendor_forms = [
        str(vendor_b.resolve()),
        os.path.realpath(str(vendor_b)),
        str(vendor_b),
        os.path.join("vendor", "b"),
        "vendor/b",
    ]
    for form in sorted(set(vendor_forms), key=len, reverse=True):
        remainder = remainder.replace(form, "")
    b_forms = [
        "../b",
        os.path.join("..", "b"),
        str(b_dir.resolve()),
        os.path.realpath(str(b_dir)),
        str(b_dir),
        str(a_dir / ".." / "b"),
    ]
    assert any(form in remainder for form in b_forms), message