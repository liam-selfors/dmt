import importlib.util
import os
import sys
import types

import pytest

import package_manager


def _tool_root():
    here = os.path.abspath(package_manager.__file__)
    d = os.path.dirname(here)
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_file(module_name, path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_project_config():
    root = _tool_root()
    if root is None:
        return None
    base = os.path.join(root, "gen", "project-config")
    flat = os.path.join(base, "project_config.py")
    pkg = os.path.join(base, "project_config", "__init__.py")
    if os.path.isfile(flat):
        return _load_file("_acpkg006_project_config", flat)
    if os.path.isfile(pkg):
        return _load_file("_acpkg006_project_config", pkg)
    return None


def _make_project(project_dir):
    pc = _load_project_config()
    if pc is not None:
        return pc.load_project(str(project_dir))
    return types.SimpleNamespace(
        name="shop",
        version="0.1.0",
        project_dir=os.path.abspath(str(project_dir)),
        profile="shop",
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


def test_install_failure_keeps_previous_dir_and_clean_is_idempotent(tmp_path):
    # Local package "dims"
    dims_src = tmp_path / "dims_src"
    dims_src.mkdir()
    (dims_src / "dmt_project.yml").write_text("name: dims\nconfig-version: 1\n")
    (dims_src / "models").mkdir()

    # Minimal project "shop"
    proj = tmp_path / "shop"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "models").mkdir()
    (proj / "packages.yml").write_text("packages:\n  - local: ../dims_src\n")

    project = _make_project(proj)

    package_manager.install(project)
    install_dir = proj / "dmt_packages"
    dims_dir = install_dir / "dims"
    assert dims_dir.is_dir(), "precondition: dims installed"

    # Change packages.yml to list a missing local path
    (proj / "packages.yml").write_text(
        "packages:\n  - local: ../does_not_exist_pkg\n"
    )
    project = _make_project(proj)

    with pytest.raises(package_manager.PackageError):
        package_manager.install(project)
    assert dims_dir.is_dir(), "failed install must leave previous directory unchanged"

    package_manager.clean(project)
    assert not install_dir.exists(), "clean must delete the install directory"

    # Second clean: nothing to delete, must not raise
    package_manager.clean(project)
    assert not install_dir.exists()