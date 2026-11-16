import importlib.util
import os
import sys

import pytest

import package_manager


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = os.path.dirname(os.path.abspath(package_manager.__file__))
    cur = here
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            raise RuntimeError("no 'gen' directory above package_manager")
        cur = parent


def _load_project_config():
    root = _tool_root()
    base = os.path.join(root, "gen", "project-config")
    flat = os.path.join(base, "project_config.py")
    pkg = os.path.join(base, "project_config", "__init__.py")
    path = flat if os.path.isfile(flat) else pkg
    module_name = "project_config"
    if module_name in sys.modules:
        existing = sys.modules[module_name]
        if os.path.abspath(getattr(existing, "__file__", "") or "") == os.path.abspath(path):
            return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _minimal(project_dir, name):
    os.makedirs(project_dir, exist_ok=True)
    _write(os.path.join(project_dir, "dmt_project.yml"),
           "name: %s\nconfig-version: 1\n" % name)


def _packages(project_dir, locations):
    lines = ["packages:"]
    for loc in locations:
        lines.append("  - local: %s" % loc)
    _write(os.path.join(project_dir, "packages.yml"), "\n".join(lines) + "\n")


def _build(base, with_variant):
    shop = os.path.join(base, "shop")
    _minimal(shop, "shop")
    a_dir = os.path.join(shop, "a")
    _minimal(a_dir, "a")
    b_dir = os.path.join(shop, "pkg_b_one")
    _minimal(b_dir, "b")
    _packages(a_dir, ["../pkg_b_one"])
    locations = ["a"]
    if with_variant:
        other = os.path.join(shop, "pkg_b_two")
        _minimal(other, "b")
        locations.append("pkg_b_two")
    _packages(shop, locations)
    return shop


def test_recursive_install_and_duplicate_name_conflict(tmp_path):
    pc = _load_project_config()

    # Base case: recursive install of a and (transitively) b.
    base = os.path.realpath(str(tmp_path / "base"))
    shop = _build(base, with_variant=False)
    project = pc.load_project(shop)
    installed = package_manager.install(project)

    names = [field(p, "name") for p in installed]
    assert sorted(names) == ["a", "b"], names  # each exactly once
    install_root = os.path.join(shop, "dmt_packages")
    assert os.path.exists(os.path.join(install_root, "a"))
    assert os.path.exists(os.path.join(install_root, "b"))
    assert os.path.isfile(os.path.join(install_root, "a", "dmt_project.yml"))
    assert os.path.isfile(os.path.join(install_root, "b", "dmt_project.yml"))
    for p in installed:
        assert field(p, "kind") == "local"
        assert field(p, "commit") is None

    # Variant: shop also lists a different directory whose project is named "b".
    vbase = os.path.realpath(str(tmp_path / "variant"))
    vshop = _build(vbase, with_variant=True)
    vproject = pc.load_project(vshop)
    with pytest.raises(package_manager.PackageError) as excinfo:
        package_manager.install(vproject)
    message = str(excinfo.value)
    assert "pkg_b_one" in message, message
    assert "pkg_b_two" in message, message