import package_manager

import dataclasses
import importlib.util
import os
import sys

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    path = os.path.abspath(package_manager.__file__)
    cur = os.path.dirname(path)
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _load_project_config_module():
    root = _tool_root()
    if root is None:
        return None
    base = os.path.join(root, "gen", "project-config")
    candidates = [
        os.path.join(base, "project_config.py"),
        os.path.join(base, "project_config", "__init__.py"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            module_name = "project_config"
            if module_name in sys.modules:
                return sys.modules[module_name]
            spec = importlib.util.spec_from_file_location(module_name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            return module
    return None


@dataclasses.dataclass
class _FallbackProjectConfig:
    name: str
    version: str
    project_dir: str
    profile: str
    model_paths: list
    target_path: str
    packages_install_path: str
    vars: dict
    cli_vars: dict
    defaults: dict
    models: dict
    lint: dict
    quoting: dict
    on_apply_start: list
    on_apply_end: list


def _load_project(project_dir):
    mod = _load_project_config_module()
    if mod is not None and hasattr(mod, "load_project"):
        return mod.load_project(str(project_dir))
    name = None
    with open(os.path.join(project_dir, "dmt_project.yml")) as fh:
        for line in fh:
            if line.startswith("name:"):
                name = line.split(":", 1)[1].strip()
    return _FallbackProjectConfig(
        name=name,
        version="0.1.0",
        project_dir=os.path.abspath(str(project_dir)),
        profile=name,
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={"schema": None, "enforcement": "auto",
                  "strict_constraints": False, "audit_schema": None},
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def _minimal_project(directory, name):
    _write(os.path.join(directory, "dmt_project.yml"),
           "name: %s\nconfig-version: 1\n" % name)


def test_install_local_package_copies_and_names_by_package_project(tmp_path):
    # First project: shop with a local package dims
    shop = tmp_path / "shop"
    shop.mkdir()
    _minimal_project(str(shop), "shop")
    _write(str(shop / "packages.yml"),
           "packages:\n  - local: vendor/dims_src\n")
    dims_src = shop / "vendor" / "dims_src"
    _minimal_project(str(dims_src), "dims")
    _write(str(dims_src / "models" / "d.yml"), "entities: []\n")
    _write(str(dims_src / "target" / "manifest.json"), "{}\n")

    project = _load_project(str(shop))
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

    # Second project: points at a directory without dmt_project.yml
    other = tmp_path / "other"
    other.mkdir()
    _minimal_project(str(other), "other")
    _write(str(other / "packages.yml"),
           "packages:\n  - local: vendor/nothing\n")
    nothing = other / "vendor" / "nothing"
    _write(str(nothing / "models" / "x.yml"), "entities: []\n")

    other_project = _load_project(str(other))
    with pytest.raises(package_manager.PackageError):
        package_manager.install(other_project)