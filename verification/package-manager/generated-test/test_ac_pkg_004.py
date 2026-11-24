# hotdocs-criterion: sha256:28052b46188645493c60640351566a5c4d69562336773886d4d0653db99b141f
import hashlib
import importlib.util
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


def _load_project_config_module():
    gen = next(p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _git(cwd, *args):
    env = dict(os.environ)
    env["GIT_AUTHOR_NAME"] = "Test"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    result = subprocess.run(
        ["git"] + list(args),
        cwd=str(cwd),
        env=env,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip()


def _lock_text(project_dir):
    return (Path(project_dir) / "package-lock.yml").read_text(encoding="utf-8")


def _lock_sha(text):
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("packages_sha256:"):
            value = stripped[len("packages_sha256:"):].strip()
            return value.strip("'\"")
    return None


def _lock_commits(text):
    commits = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- "):
            stripped = stripped[2:].strip()
        if stripped.startswith("commit:"):
            commits.append(stripped[len("commit:"):].strip().strip("'\""))
    return commits


def _git_entry(installed):
    entries = [p for p in installed if field(p, "kind") == "git"]
    assert len(entries) == 1, installed
    return entries[0]


def test_ac_pkg_004_lock_upgrade_and_hash_mismatch(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git is not available")

    # A git repository holding a minimal dmt package "dims", branch main.
    repo = tmp_path / "dims_repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    (repo / "dmt_project.yml").write_text("name: dims\nconfig-version: 1\n", encoding="utf-8")
    (repo / "README.md").write_text("first\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "c1")
    c1 = _git(repo, "rev-parse", "HEAD")

    # The root project declaring the git package at revision "main".
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    url = repo.resolve().as_uri()
    packages_text = "packages:\n  - git: " + repr(url) + "\n    revision: main\n"
    packages_path = project_dir / "packages.yml"
    packages_path.write_text(packages_text, encoding="utf-8")

    project_config = _load_project_config_module()
    project = project_config.load_project(str(project_dir))

    # First install: resolves C1 and writes the lock.
    first = package_manager.install(project)
    assert field(_git_entry(first), "commit") == c1
    lock1 = _lock_text(project_dir)
    assert _lock_commits(lock1) == [c1]
    assert _lock_sha(lock1) == hashlib.sha256(packages_path.read_bytes()).hexdigest()

    # New commit C2 on main.
    (repo / "README.md").write_text("second\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "c2")
    c2 = _git(repo, "rev-parse", "HEAD")
    assert c2 != c1

    # Second install honours the lock: stays at C1.
    second = package_manager.install(project)
    assert field(_git_entry(second), "commit") == c1
    assert _lock_commits(_lock_text(project_dir)) == [c1]

    # Upgrade moves to C2 and rewrites the lock with C2.
    upgraded = package_manager.install(project, upgrade=True)
    assert field(_git_entry(upgraded), "commit") == c2
    lock_up = _lock_text(project_dir)
    assert _lock_commits(lock_up) == [c2]
    assert _lock_sha(lock_up) == hashlib.sha256(packages_path.read_bytes()).hexdigest()

    # Restore the C1 lock (its hash still matches packages.yml): lock applies again.
    (project_dir / "package-lock.yml").write_text(lock1, encoding="utf-8")
    again = package_manager.install(project)
    assert field(_git_entry(again), "commit") == c1

    # Edit packages.yml whitespace only: hash no longer matches, so C2 installs.
    packages_path.write_text(packages_text + "\n", encoding="utf-8")
    project = project_config.load_project(str(project_dir))
    edited = package_manager.install(project)
    assert field(_git_entry(edited), "commit") == c2
    lock_edit = _lock_text(project_dir)
    assert _lock_commits(lock_edit) == [c2]
    assert _lock_sha(lock_edit) == hashlib.sha256(packages_path.read_bytes()).hexdigest()