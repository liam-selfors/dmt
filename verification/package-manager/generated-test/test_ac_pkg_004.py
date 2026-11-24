# hotdocs-criterion: sha256:a3898389fbc56268d1a60cf1e8835b61e77a4e0aa9a1bc78ff0f3d49d7cf9535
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


def _project_config():
    gen = next(p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    path = base / "project_config.py"
    if not path.is_file():
        path = base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _git(cwd, *args):
    cmd = [
        "git",
        "-c", "user.name=Test",
        "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false",
        "-c", "init.defaultBranch=main",
    ] + list(args)
    out = subprocess.run(cmd, cwd=str(cwd), check=True, capture_output=True, text=True)
    return out.stdout.strip()


def _lock_commits(text):
    return re.findall(r"commit:\s*['\"]?([0-9a-fA-F]{40})", text)


def _lock_sha(text):
    m = re.search(r"packages_sha256:\s*['\"]?([0-9a-fA-F]{64})", text)
    return m.group(1).lower() if m else None


def _git_entry(installed):
    entries = [p for p in installed if field(p, "kind") == "git"]
    assert len(entries) == 1, installed
    return entries[0]


def test_ac_pkg_004_lock_pins_until_upgrade_or_packages_edit(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git is not available")

    project_config = _project_config()

    # Package repository "dims" on branch main
    repo = tmp_path / "dims"
    (repo / "models").mkdir(parents=True)
    (repo / "dmt_project.yml").write_text("name: dims\nconfig-version: 1\n")
    (repo / "models" / ".keep").write_text("")
    (repo / "VERSION").write_text("v1\n")
    _git(repo, "init")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "c1")
    c1 = _git(repo, "rev-parse", "HEAD").lower()

    # Root project
    proj = tmp_path / "shop"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    url = repo.resolve().as_uri()
    packages_text = (
        "packages:\n"
        + "  - git: " + repr(url) + "\n"
        + "    revision: main\n"
    )
    packages_path = proj / "packages.yml"
    packages_path.write_text(packages_text)
    lock_path = proj / "package-lock.yml"

    def install(**kwargs):
        project = project_config.load_project(str(proj))
        return package_manager.install(project, **kwargs)

    # First install at main -> C1, lock written with C1
    first = install()
    entry = _git_entry(first)
    assert field(entry, "commit").lower() == c1
    assert lock_path.is_file()
    lock_c1_text = lock_path.read_text()
    assert [c.lower() for c in _lock_commits(lock_c1_text)] == [c1]
    assert _lock_sha(lock_c1_text) == hashlib.sha256(packages_path.read_bytes()).hexdigest()

    # New commit C2 on main
    (repo / "VERSION").write_text("v2\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "c2")
    c2 = _git(repo, "rev-parse", "HEAD").lower()
    assert c2 != c1

    # Second install: lock applies, stays at C1
    second = install()
    entry = _git_entry(second)
    assert field(entry, "commit").lower() == c1
    assert (Path(field(entry, "path")) / "VERSION").read_text() == "v1\n"
    assert [c.lower() for c in _lock_commits(lock_path.read_text())] == [c1]

    # Upgrade: moves to C2 and rewrites the lock with C2
    upgraded = install(upgrade=True)
    entry = _git_entry(upgraded)
    assert field(entry, "commit").lower() == c2
    assert (Path(field(entry, "path")) / "VERSION").read_text() == "v2\n"
    upgraded_lock = lock_path.read_text()
    assert [c.lower() for c in _lock_commits(upgraded_lock)] == [c2]
    assert _lock_sha(upgraded_lock) == hashlib.sha256(packages_path.read_bytes()).hexdigest()

    # Restore the C1 lock (valid for the current packages.yml), then edit
    # packages.yml whitespace only: the hash no longer matches, so C2 installs.
    lock_path.write_text(lock_c1_text)
    packages_path.write_text(packages_text + "\n\n")
    assert hashlib.sha256(packages_path.read_bytes()).hexdigest() != _lock_sha(lock_c1_text)

    edited = install()
    entry = _git_entry(edited)
    assert field(entry, "commit").lower() == c2
    assert (Path(field(entry, "path")) / "VERSION").read_text() == "v2\n"
    final_lock = lock_path.read_text()
    assert [c.lower() for c in _lock_commits(final_lock)] == [c2]
    assert _lock_sha(final_lock) == hashlib.sha256(packages_path.read_bytes()).hexdigest()