# hotdocs-criterion: sha256:015f61e7610f142ba302a321b237fd551317422f9226a14b7a607b7cb3fdc8f6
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


def _git_env():
    env = dict(os.environ)
    env["GIT_AUTHOR_NAME"] = "Test"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _git(repo, *args):
    cmd = [
        "git",
        "-c", "commit.gpgsign=false",
        "-c", "tag.gpgsign=false",
        "-c", "init.defaultBranch=main",
    ] + list(args)
    result = subprocess.run(
        cmd, cwd=str(repo), env=_git_env(), capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def _write_minimal_project(directory, name):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(
        "name: " + name + "\nconfig-version: 1\n", encoding="utf-8"
    )


def _write_shop(shop_dir, location, revision):
    _write_minimal_project(shop_dir, "shop")
    text = (
        "packages:\n"
        "  - git: " + json.dumps(location) + "\n"
        "    revision: " + json.dumps(revision) + "\n"
        "    subdirectory: pkg\n"
    )
    (shop_dir / "packages.yml").write_text(text, encoding="utf-8")


@pytest.fixture
def git_repo(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    repo = tmp_path / "gitdims_repo"
    repo.mkdir()
    _git(repo, "init")
    pkg = repo / "pkg"
    _write_minimal_project(pkg, "gitdims")
    (pkg / "marker.txt").write_text("v1 content\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "first")
    _git(repo, "tag", "v1")
    (pkg / "marker.txt").write_text("v2 content\n", encoding="utf-8")
    (pkg / "only_in_v2.txt").write_text("new\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "second")
    _git(repo, "tag", "v2")
    v1_commit = _git(repo, "rev-parse", "v1^{commit}")
    v2_commit = _git(repo, "rev-parse", "v2^{commit}")
    assert v1_commit != v2_commit
    return repo, v1_commit


def test_install_git_package_at_revision_v1(tmp_path, git_repo):
    repo, v1_commit = git_repo
    project_config = _load_project_config()

    shop_dir = tmp_path / "shop"
    _write_shop(shop_dir, str(repo), "v1")
    project = project_config.load_project(str(shop_dir))

    installed = package_manager.install(project)
    entries = [p for p in installed if field(p, "name") == "gitdims"]
    assert len(entries) == 1
    entry = entries[0]

    assert field(entry, "kind") == "git"
    assert field(entry, "revision") == "v1"
    assert field(entry, "commit") == v1_commit

    dest = shop_dir / "dmt_packages" / "gitdims"
    assert dest.is_dir()
    assert Path(field(entry, "path")).resolve() == dest.resolve()
    assert (dest / "marker.txt").read_text(encoding="utf-8") == "v1 content\n"
    assert not (dest / "only_in_v2.txt").exists()
    assert (dest / "dmt_project.yml").is_file()
    assert not (dest / ".git").exists()
    # subdirectory content was copied, not the repository root
    assert not (dest / "pkg").exists()


def test_install_unknown_revision_raises_package_error(tmp_path, git_repo):
    repo, _ = git_repo
    project_config = _load_project_config()

    shop_dir = tmp_path / "shop_bad"
    _write_shop(shop_dir, str(repo), "nope")
    project = project_config.load_project(str(shop_dir))

    with pytest.raises(package_manager.PackageError):
        package_manager.install(project)