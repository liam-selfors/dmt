# hotdocs-criterion: sha256:ef3d37e90e25d51838e0b29df37bfbceaa1d6c98f446cfc0359ad193a0e0e2f8
import importlib.util
import sys
from pathlib import Path

import pytest

import package_manager


_MISSING = object()


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _pcfile():
    gen = next(
        p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    if flat.is_file():
        return flat
    return base / "project_config" / "__init__.py"


@pytest.fixture
def restore_project_config():
    saved = sys.modules.get("project_config", _MISSING)
    try:
        yield
    finally:
        if saved is _MISSING:
            sys.modules.pop("project_config", None)
        else:
            sys.modules["project_config"] = saved


def _make_projects(tmp_path):
    shop = tmp_path / "shop"
    a = tmp_path / "a"
    shop.mkdir()
    a.mkdir()
    (shop / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (shop / "packages.yml").write_text("packages:\n  - local: ../a\n")
    (a / "dmt_project.yml").write_text("name: a\nconfig-version: 1\n")
    return shop


def _assert_installed_a(shop, result):
    installed = shop / "dmt_packages" / "a"
    assert installed.exists()
    assert (installed / "dmt_project.yml").is_file()
    names = [field(p, "name") for p in result]
    assert names == ["a"]


def test_ac_pkg_007_shared_module_reused(tmp_path, restore_project_config):
    pcfile = _pcfile()
    shop = _make_projects(tmp_path)

    pc = load_module(str(pcfile), "project_config")
    project = pc.load_project(str(shop))

    result = package_manager.install(project)

    _assert_installed_a(shop, result)
    assert sys.modules["project_config"] is pc


def test_ac_pkg_007_foreign_module_not_used(tmp_path, restore_project_config):
    pcfile = _pcfile()
    shop = _make_projects(tmp_path)

    real = load_module(str(pcfile), "project_config")
    project = real.load_project(str(shop))

    other_dir = tmp_path / "other"
    other_dir.mkdir()
    other_file = other_dir / "project_config.py"
    other_file.write_text(
        "def load_project(project_dir, *, cli_vars=None):\n"
        "    raise RuntimeError("
        + repr("foreign project_config must not be used")
        + ")\n"
    )
    load_module(str(other_file), "project_config")
    assert Path(sys.modules["project_config"].__file__).resolve() == other_file.resolve()

    result = package_manager.install(project)

    _assert_installed_a(shop, result)
    current = sys.modules["project_config"]
    assert Path(current.__file__).resolve() == pcfile.resolve()