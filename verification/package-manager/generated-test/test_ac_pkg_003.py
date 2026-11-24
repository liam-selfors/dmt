# hotdocs-criterion: sha256:4a821d772dc57bc0e9a86d9f16fe047a400f738eb08c7ac7323074b2431161e7
import importlib.util
import json
import os
import shutil
import subprocess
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
    return load_module(str(path), "project_config")


def _git(cwd, *args):
    cmd = [
        "git",
        "-c", "user.name=Test",
        "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false",
        "-c", "tag.gpgsign=false",
        "-c", "init.defaultBranch=main",
    ] + list(args)
    env = dict(os.environ)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(
        cmd, cwd=str(cwd), env=env, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def _write_minimal_project(directory, name):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n", encoding="utf-8"
    )


def _write_packages_yml(project_dir, location, revision, subdirectory):
    text = (
        "packages:\n"
        + "  - git: " + json.dumps(location) + "\n"
        + "    revision: " + json.dumps(revision) + "\n"
        + "    subdirectory: " + json.dumps(subdirectory) + "\n"
    )
    (project_dir / "packages.yml").write_text(text, encoding="utf-8")


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_ac_pkg_003_git_package_install(tmp_path):
    project_config = _load_project_config()

    repo = tmp_path / "gitrepo"
    repo.mkdir()
    _git(repo, "init")
    pkg = repo / "pkg"
    _write_minimal_project(pkg, "gitdims")
    (pkg / "marker.txt").write_text("v1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "first")
    _git(repo, "tag", "v1")
    v1_commit = _git(repo, "rev-parse", "v1^{commit}")

    (pkg / "marker.txt").write_text("v2\n", encoding="utf-8")
    (pkg / "only_in_v2.txt").write_text("new\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "second")
    _git(repo, "tag", "v2")
    v2_commit = _git(repo, "rev-parse", "v2^{commit}")
    assert v1_commit != v2_commit

    shop = tmp_path / "shop"
    _write_minimal_project(shop, "shop")
    _write_packages_yml(shop, str(repo), "v1", "pkg")

    project = project_config.load_project(str(shop))
    installed = package_manager.install(project)

    matches = [p for p in installed if field(p, "name") == "gitdims"]
    assert len(matches) == 1
    entry = matches[0]
    assert field(entry, "kind") == "git"
    assert field(entry, "commit") == v1_commit

    dest = shop / "dmt_packages" / "gitdims"
    assert dest.is_dir()
    assert (dest / "marker.txt").read_text(encoding="utf-8") == "v1\n"
    assert not (dest / "only_in_v2.txt").exists()
    assert (dest / "dmt_project.yml").is_file()
    assert not (dest / ".git").exists()
    assert Path(field(entry, "path")).resolve() == dest.resolve()

    shop2 = tmp_path / "shop2"
    _write_minimal_project(shop2, "shop")
    _write_packages_yml(shop2, str(repo), "nope", "pkg")
    project2 = project_config.load_project(str(shop2))
    with pytest.raises(package_manager.PackageError):
        package_manager.install(project2)