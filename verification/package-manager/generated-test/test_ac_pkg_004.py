# hotdocs-criterion: sha256:656e86cab8e4a8dddc9b813ca6945b2e9ba7c2f5d9c7d6c1a80845540920255e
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


def _load_project_config():
    gen = next(p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    path = base / "project_config.py"
    if not path.is_file():
        path = base / "project_config" / "__init__.py"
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
    result = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", *args],
        cwd=str(repo),
        env=_git_env(),
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _commit(repo, marker):
    (repo / "marker.txt").write_text(marker + "\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", marker)
    return _git(repo, "rev-parse", "HEAD")


def _lock_commits(text):
    return re.findall(r"commit:\s*['\"]?([0-9a-f]{40})", text)


def _lock_sha(text):
    m = re.search(r"packages_sha256:\s*['\"]?([0-9a-fA-F]{64})", text)
    assert m is not None, "package-lock.yml has no packages_sha256: " + repr(text)
    return m.group(1).lower()


def _git_packages(installed):
    return [p for p in installed if field(p, "kind") == "git"]


def test_lock_pins_until_upgrade_or_packages_yml_changes(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not available")

    project_config = _load_project_config()

    # Package repository with a commit C1 on main.
    repo = tmp_path / "dims_repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    (repo / "dmt_project.yml").write_text("name: dims\nconfig-version: 1\n")
    (repo / "models").mkdir()
    (repo / "models" / ".keep").write_text("")
    c1 = _commit(repo, "one")
    url = repo.resolve().as_uri()

    # Root project depending on it at revision "main".
    proj = tmp_path / "shop"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    packages_text = "packages:\n  - git: " + repr(url) + "\n    revision: main\n"
    (proj / "packages.yml").write_text(packages_text)
    lock_path = proj / "package-lock.yml"

    project = project_config.load_project(str(proj))

    # First install: resolves C1 and writes the lock.
    first = _git_packages(package_manager.install(project))
    assert len(first) == 1
    assert field(first[0], "commit") == c1
    assert (Path(field(first[0], "path")) / "marker.txt").read_text().strip() == "one"
    assert lock_path.is_file()
    lock_c1 = lock_path.read_text()
    assert _lock_commits(lock_c1) == [c1]
    original_sha = hashlib.sha256((proj / "packages.yml").read_bytes()).hexdigest()
    assert _lock_sha(lock_c1) == original_sha

    # New commit C2 on main.
    c2 = _commit(repo, "two")
    assert c2 != c1

    # Second install: lock applies, stays at C1.
    project = project_config.load_project(str(proj))
    second = _git_packages(package_manager.install(project))
    assert len(second) == 1
    assert field(second[0], "commit") == c1
    assert (Path(field(second[0], "path")) / "marker.txt").read_text().strip() == "one"
    assert _lock_commits(lock_path.read_text()) == [c1]

    # Upgrade: moves to C2 and rewrites the lock.
    upgraded = _git_packages(package_manager.install(project, upgrade=True))
    assert len(upgraded) == 1
    assert field(upgraded[0], "commit") == c2
    assert (Path(field(upgraded[0], "path")) / "marker.txt").read_text().strip() == "two"
    lock_after_upgrade = lock_path.read_text()
    assert _lock_commits(lock_after_upgrade) == [c2]
    assert _lock_sha(lock_after_upgrade) == original_sha

    # Restore the C1 lock so the hash-mismatch case is meaningful;
    # sanity check that this lock pins to C1 again while it matches.
    lock_path.write_text(lock_c1)
    project = project_config.load_project(str(proj))
    pinned = _git_packages(package_manager.install(project))
    assert field(pinned[0], "commit") == c1

    # Edit packages.yml whitespace only: hash no longer matches, so C2 installs.
    lock_path.write_text(lock_c1)
    (proj / "packages.yml").write_text(packages_text + "\n\n")
    edited_sha = hashlib.sha256((proj / "packages.yml").read_bytes()).hexdigest()
    assert edited_sha != original_sha
    project = project_config.load_project(str(proj))
    edited = _git_packages(package_manager.install(project))
    assert len(edited) == 1
    assert field(edited[0], "commit") == c2
    assert (Path(field(edited[0], "path")) / "marker.txt").read_text().strip() == "two"
    lock_after_edit = lock_path.read_text()
    assert _lock_commits(lock_after_edit) == [c2]
    assert _lock_sha(lock_after_edit) == edited_sha