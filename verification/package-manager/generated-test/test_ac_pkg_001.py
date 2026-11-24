# hotdocs-criterion: sha256:1c3e25acc6aa89d5b2dd4ec39208c45fbeda21e03c6cb335bf59ed7d6eb83045
import importlib.util
import json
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


def _kind_text(kind):
    if isinstance(kind, str):
        return kind
    value = getattr(kind, "value", None)
    if isinstance(value, str):
        return value
    return str(kind)


def _project_config_module():
    gen = next(
        p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _make_project(root, name, packages_content):
    project_dir = root / name
    project_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n", encoding="utf-8"
    )
    if packages_content is not None:
        (project_dir / "packages.yml").write_text(
            json.dumps(packages_content), encoding="utf-8"
        )
    return project_dir


def test_ac_pkg_001_read_packages_parses_and_validates(tmp_path):
    project_config = _project_config_module()

    shop_dir = _make_project(
        tmp_path,
        "shop",
        {
            "packages": [
                {"local": "../dims"},
                {"git": "https://u:tok@h/x.git", "revision": "v1"},
            ]
        },
    )
    both_dir = _make_project(
        tmp_path, "both", {"packages": [{"local": "a", "git": "b"}]}
    )
    norev_dir = _make_project(tmp_path, "norev", {"packages": [{"git": "b"}]})
    unknown_dir = _make_project(
        tmp_path, "unknownkey", {"packages": [{"local": "a", "colour": 1}]}
    )
    toplist_dir = _make_project(tmp_path, "toplist", [{"local": "a"}])
    nopkgs_dir = _make_project(tmp_path, "nopkgs", None)

    # First project: two specs, in order.
    shop = project_config.load_project(str(shop_dir))
    specs = package_manager.read_packages(shop)
    specs = list(specs)
    assert len(specs) == 2

    first, second = specs
    assert _kind_text(field(first, "kind")) == "local"
    assert field(first, "location") == "../dims"
    assert field(first, "revision") is None
    assert field(first, "subdirectory") is None

    assert _kind_text(field(second, "kind")) == "git"
    assert field(second, "location") == "https://u:tok@h/x.git"
    assert field(second, "revision") == "v1"
    assert field(second, "subdirectory") is None

    # Invalid packages.yml files raise PackageError.
    for bad_dir in (both_dir, norev_dir, unknown_dir, toplist_dir):
        project = project_config.load_project(str(bad_dir))
        with pytest.raises(package_manager.PackageError):
            package_manager.read_packages(project)

    # Project without packages.yml returns [].
    nopkgs = project_config.load_project(str(nopkgs_dir))
    assert list(package_manager.read_packages(nopkgs)) == []