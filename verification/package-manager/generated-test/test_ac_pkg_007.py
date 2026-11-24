# hotdocs-criterion: sha256:a9143ea3772fb0abf308f0b7bc8c85a0c61b2003708c59285c60fa7e9b5b58dc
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


def _tool_root():
    gen = next(
        p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _pcfile():
    base = _tool_root() / "gen" / "project-config"
    flat = base / "project_config.py"
    if flat.is_file():
        return flat
    return base / "project_config" / "__init__.py"


_MISSING = object()


@pytest.fixture
def restore_project_config():
    saved = sys.modules.get("project_config", _MISSING)
    yield
    if saved is _MISSING:
        sys.modules.pop("project_config", None)
    else:
        sys.modules["project_config"] = saved


def _write_minimal(project_dir, name):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n"
    )


def _build_projects(tmp_path):
    shop = tmp_path / "shop"
    a = tmp_path / "a"
    _write_minimal(shop, "shop")
    _write_minimal(a, "a")
    (shop / "packages.yml").write_text("packages:\n  - local: ../a\n")
    return shop, a


def _assert_a_installed(shop, result):
    names = [field(p, "name") for p in result]
    assert "a" in names
    installed = shop / "dmt_packages" / "a"
    assert installed.is_dir()
    assert (installed / "dmt_project.yml").is_file()


def test_existing_same_file_module_is_reused(tmp_path, restore_project_config):
    shop, _ = _build_projects(tmp_path)
    pcfile = _pcfile()
    pc = load_module(str(pcfile), "project_config")
    project = pc.load_project(str(shop))

    result = package_manager.install(project, repo_root=str(_tool_root()))

    _assert_a_installed(shop, result)
    assert sys.modules["project_config"] is pc


def test_foreign_module_under_name_is_not_used(tmp_path, restore_project_config):
    shop, _ = _build_projects(tmp_path)
    pcfile = _pcfile()
    pc = load_module(str(pcfile), "project_config")
    project = pc.load_project(str(shop))

    other_dir = tmp_path / "other"
    other_dir.mkdir()
    other_file = other_dir / "project_config.py"
    source = (
        "class ConfigError(Exception):\n"
        "    pass\n"
        "\n"
        "\n"
        "def load_project(project_dir, *, cli_vars=None):\n"
        "    raise RuntimeError(" + repr("wrong project_config module used") + ")\n"
    )
    other_file.write_text(source)
    load_module(str(other_file), "project_config")
    assert Path(sys.modules["project_config"].__file__).resolve() == other_file.resolve()

    result = package_manager.install(project, repo_root=str(_tool_root()))

    _assert_a_installed(shop, result)
    current = sys.modules["project_config"]
    assert Path(current.__file__).resolve() == pcfile.resolve()