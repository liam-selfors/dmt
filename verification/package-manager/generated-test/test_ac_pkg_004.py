import package_manager

import dataclasses
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def _tool_root():
    here = os.path.dirname(os.path.abspath(package_manager.__file__))
    cur = here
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
    for path in (
        os.path.join(base, "project_config.py"),
        os.path.join(base, "project_config", "__init__.py"),
    ):
        if os.path.isfile(path):
            module_name = "project_config"
            spec = importlib.util.spec_from_file_location(module_name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            return module
    return None


def _make_project(project_dir):
    mod = None
    try:
        mod = _load_project_config_module()
    except Exception:
        mod = None
    if mod is not None and hasattr(mod, "load_project"):
        return mod.load_project(project_dir)
    return _FallbackProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=os.path.abspath(project_dir),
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


def _git(cwd, *args):
    out = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "-c", "commit.gpgsign=false", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    )
    return out.stdout.strip()


def _lock_commits(lock_text):
    return re.findall(r"commit:\s*['\"]?([0-9a-f]{40})", lock_text)


def _lock_sha(lock_text):
    m = re.search(r"packages_sha256:\s*['\"]?([0-9a-fA-F]{64})", lock_text)
    return m.group(1).lower() if m else None


def _git_entry(installed):
    gits = [p for p in installed if field(p, "kind") == "git"]
    assert len(gits) == 1, installed
    return gits[0]


def test_ac_pkg_004_lock_respected_upgrade_and_hash_mismatch(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not available")

    # Package repository with branch main
    pkg_repo = tmp_path / "dims_repo"
    pkg_repo.mkdir()
    _git(str(pkg_repo), "init")
    _git(str(pkg_repo), "symbolic-ref", "HEAD", "refs/heads/main")
    (pkg_repo / "dmt_project.yml").write_text("name: dims\nconfig-version: 1\n")
    (pkg_repo / "models").mkdir()
    (pkg_repo / "models" / "readme.txt").write_text("c1\n")
    _git(str(pkg_repo), "add", "-A")
    _git(str(pkg_repo), "commit", "-m", "c1")
    c1 = _git(str(pkg_repo), "rev-parse", "HEAD")

    # Root project
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    url = "file://" + str(pkg_repo)
    packages_path = project_dir / "packages.yml"
    packages_path.write_text(
        "packages:\n  - git: " + url + "\n    revision: main\n"
    )
    lock_path = project_dir / "package-lock.yml"

    repo_root = tmp_path / "repo_root"
    repo_root.mkdir()

    project = _make_project(str(project_dir))

    # First install -> C1, lock written with C1
    installed = package_manager.install(project, repo_root=str(repo_root))
    entry = _git_entry(installed)
    assert field(entry, "commit") == c1
    assert lock_path.is_file()
    lock1 = lock_path.read_text()
    assert _lock_commits(lock1) == [c1]
    assert _lock_sha(lock1) == hashlib.sha256(packages_path.read_bytes()).hexdigest()

    # New commit C2 on main
    (pkg_repo / "marker_c2.txt").write_text("c2\n")
    _git(str(pkg_repo), "add", "-A")
    _git(str(pkg_repo), "commit", "-m", "c2")
    c2 = _git(str(pkg_repo), "rev-parse", "HEAD")
    assert c2 != c1

    # Second install: lock applies, stays at C1
    installed = package_manager.install(project, repo_root=str(repo_root))
    entry = _git_entry(installed)
    assert field(entry, "commit") == c1
    assert not os.path.exists(os.path.join(field(entry, "path"), "marker_c2.txt"))
    assert _lock_commits(lock_path.read_text()) == [c1]

    # Upgrade: moves to C2 and rewrites lock
    installed = package_manager.install(project, upgrade=True, repo_root=str(repo_root))
    entry = _git_entry(installed)
    assert field(entry, "commit") == c2
    assert os.path.exists(os.path.join(field(entry, "path"), "marker_c2.txt"))
    assert _lock_commits(lock_path.read_text()) == [c2]

    # Restore the C1 lock (valid for current packages.yml) and confirm it applies
    lock_path.write_text(lock1)
    installed = package_manager.install(project, repo_root=str(repo_root))
    assert field(_git_entry(installed), "commit") == c1

    # Whitespace-only edit of packages.yml: hash mismatch -> lock ignored -> C2
    packages_path.write_bytes(packages_path.read_bytes() + b"\n")
    installed = package_manager.install(project, repo_root=str(repo_root))
    entry = _git_entry(installed)
    assert field(entry, "commit") == c2
    assert os.path.exists(os.path.join(field(entry, "path"), "marker_c2.txt"))
    lock_after = lock_path.read_text()
    assert _lock_commits(lock_after) == [c2]
    assert _lock_sha(lock_after) == hashlib.sha256(packages_path.read_bytes()).hexdigest()