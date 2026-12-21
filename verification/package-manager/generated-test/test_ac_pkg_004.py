# hotdocs-criterion: sha256:3cd03a612c19631c9e0ba334060d5157ee802f86b59b4cc7760dd32e5c803119
import hashlib
import importlib.util
import os
import re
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


def _load_project_config_module():
    gen = next(
        p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


def _git_env():
    env = dict(os.environ)
    env["GIT_AUTHOR_NAME"] = "Test"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _git(cwd, *args):
    result = subprocess.run(
        ["git"] + list(args),
        cwd=str(cwd),
        env=_git_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _commit_all(repo, message):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _lock_commits(lock_path):
    text = lock_path.read_text()
    return re.findall(r"commit:\s*['\"]?([0-9a-f]{40})", text)


def _lock_sha(lock_path):
    text = lock_path.read_text()
    m = re.search(r"packages_sha256:\s*['\"]?([0-9a-f]{64})", text)
    assert m is not None, text
    return m.group(1)


def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.mark.skipif(shutil.which("git") is None, reason="git is required")
def test_ac_pkg_004_lock_upgrade_and_hash_mismatch(tmp_path):
    # Git repository holding the package "dims" on branch main.
    repo = tmp_path / "dims_repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    (repo / "dmt_project.yml").write_text("name: dims\nconfig-version: 1\n")
    (repo / "models").mkdir()
    (repo / "marker.txt").write_text("one\n")
    c1 = _commit_all(repo, "first")

    # Root project declaring the git package at revision "main".
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    url = repo.resolve().as_uri()
    packages_yml = proj / "packages.yml"
    packages_yml.write_text(
        "packages:\n" + "  - git: \"" + url + "\"\n" + "    revision: main\n"
    )

    project_config = _load_project_config_module()
    project = project_config.load_project(str(proj))

    lock_path = proj / "package-lock.yml"

    # First install at "main" -> C1, lock written with C1.
    first = package_manager.install(project)
    assert len(first) == 1
    assert field(first[0], "kind") == "git"
    assert field(first[0], "commit") == c1
    assert lock_path.is_file()
    assert _lock_commits(lock_path) == [c1]
    assert _lock_sha(lock_path) == _sha256_file(packages_yml)
    installed_path = Path(field(first[0], "path"))
    assert (installed_path / "marker.txt").read_text() == "one\n"

    # New commit C2 on main.
    (repo / "marker.txt").write_text("two\n")
    c2 = _commit_all(repo, "second")
    assert c2 != c1

    # Second install without upgrade: lock applies, stays at C1.
    second = package_manager.install(project)
    assert len(second) == 1
    assert field(second[0], "commit") == c1
    assert _lock_commits(lock_path) == [c1]
    assert (Path(field(second[0], "path")) / "marker.txt").read_text() == "one\n"

    # Upgrade: moves to C2 and rewrites the lock with C2.
    upgraded = package_manager.install(project, upgrade=True)
    assert len(upgraded) == 1
    assert field(upgraded[0], "commit") == c2
    assert _lock_commits(lock_path) == [c2]
    assert _lock_sha(lock_path) == _sha256_file(packages_yml)
    assert (Path(field(upgraded[0], "path")) / "marker.txt").read_text() == "two\n"

    # Edit packages.yml whitespace: lock hash no longer matches -> installs C2.
    packages_yml.write_text(packages_yml.read_text() + "\n\n")
    assert _lock_sha(lock_path) != _sha256_file(packages_yml)
    edited = package_manager.install(project)
    assert len(edited) == 1
    assert field(edited[0], "commit") == c2
    assert _lock_commits(lock_path) == [c2]
    assert _lock_sha(lock_path) == _sha256_file(packages_yml)
    assert (Path(field(edited[0], "path")) / "marker.txt").read_text() == "two\n"