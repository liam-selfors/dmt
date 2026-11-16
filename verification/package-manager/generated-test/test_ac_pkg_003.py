import os
import shutil
import subprocess
import sys
import importlib.util
import types

import pytest

import package_manager


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


GIT_ENV = dict(
    os.environ,
    GIT_AUTHOR_NAME="Test",
    GIT_AUTHOR_EMAIL="test@example.com",
    GIT_COMMITTER_NAME="Test",
    GIT_COMMITTER_EMAIL="test@example.com",
    GIT_CONFIG_NOSYSTEM="1",
)


def git(cwd, *args):
    result = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
        cwd=cwd,
        env=GIT_ENV,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _tool_root():
    path = os.path.dirname(os.path.abspath(package_manager.__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def _load_project_config_module():
    root = _tool_root()
    if root is None:
        return None
    base = os.path.join(root, "gen", "project-config")
    for candidate in (
        os.path.join(base, "project_config.py"),
        os.path.join(base, "project_config", "__init__.py"),
    ):
        if os.path.isfile(candidate):
            module_name = "project_config"
            spec = importlib.util.spec_from_file_location(module_name, candidate)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            return module
    return None


def _make_project(project_dir, name):
    pc = _load_project_config_module()
    if pc is not None and hasattr(pc, "load_project"):
        return pc.load_project(project_dir)
    return types.SimpleNamespace(
        name=name,
        version="0.1.0",
        project_dir=os.path.abspath(project_dir),
        profile=name,
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _make_shop(project_dir, location, revision):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "packages.yml"),
        "packages:\n"
        f"  - git: \"{location}\"\n"
        f"    revision: {revision}\n"
        "    subdirectory: pkg\n",
    )


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_git_package_install_checks_out_revision_and_records_commit(tmp_path):
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    git(str(repo), "init", "-q")

    _write(
        str(repo / "pkg" / "dmt_project.yml"),
        "name: gitdims\nconfig-version: 1\n",
    )
    _write(str(repo / "pkg" / "marker.txt"), "v1 content\n")
    _write(str(repo / "outside.txt"), "root file\n")
    git(str(repo), "add", "-A")
    git(str(repo), "commit", "-q", "-m", "first")
    git(str(repo), "tag", "v1")
    v1_commit = git(str(repo), "rev-parse", "v1^{commit}")

    _write(str(repo / "pkg" / "marker.txt"), "v2 content\n")
    _write(str(repo / "pkg" / "only_v2.txt"), "new in v2\n")
    git(str(repo), "add", "-A")
    git(str(repo), "commit", "-q", "-m", "second")
    git(str(repo), "tag", "v2")
    v2_commit = git(str(repo), "rev-parse", "v2^{commit}")
    assert v1_commit != v2_commit

    location = str(repo)

    shop = tmp_path / "shop"
    shop.mkdir()
    _make_shop(str(shop), location, "v1")
    project = _make_project(str(shop), "shop")

    installed = package_manager.install(project)
    installed = list(installed)
    assert len(installed) == 1
    pkg = installed[0]

    assert field(pkg, "name") == "gitdims"
    assert field(pkg, "kind") == "git"
    assert field(pkg, "commit") == v1_commit

    dest = shop / "dmt_packages" / "gitdims"
    assert dest.is_dir()
    assert os.path.realpath(field(pkg, "path")) == os.path.realpath(str(dest))
    assert _read(str(dest / "marker.txt")) == "v1 content\n"
    assert not (dest / "only_v2.txt").exists()
    assert (dest / "dmt_project.yml").is_file()
    # subdirectory copied, not the repo root; .git excluded
    assert not (dest / "outside.txt").exists()
    assert not (dest / "pkg").exists()
    assert not (dest / ".git").exists()

    # A nonexistent revision raises PackageError
    shop2 = tmp_path / "shop2"
    shop2.mkdir()
    _make_shop(str(shop2), location, "nope")
    project2 = _make_project(str(shop2), "shop")
    with pytest.raises(package_manager.PackageError):
        package_manager.install(project2)