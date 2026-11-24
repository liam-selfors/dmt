# hotdocs-criterion: sha256:f053e92b9f8801878b7b61ca5502e7871f7b489c3a27b34e5bda0527b27dde32
import dataclasses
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


def _load_project_config():
    gen = next(p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen")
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


def _git(cwd, *args):
    env = dict(os.environ)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"] + list(args),
        cwd=str(cwd), env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def _make_repo(tmp_path):
    repo = tmp_path / "gitrepo"
    pkg = repo / "pkg"
    pkg.mkdir(parents=True)
    _git(repo, "init", "-q")
    (pkg / "dmt_project.yml").write_text("name: gitdims\nconfig-version: 1\n")
    (pkg / "content.txt").write_text("v1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "first")
    _git(repo, "tag", "v1")
    v1 = _git(repo, "rev-parse", "HEAD")
    (pkg / "content.txt").write_text("v2\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "second")
    _git(repo, "tag", "v2")
    v2 = _git(repo, "rev-parse", "HEAD")
    assert v1 != v2
    return repo, v1


def _make_project(dir_path, repo, revision):
    dir_path.mkdir(parents=True)
    (dir_path / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    text = (
        "packages:\n"
        + "  - git: " + str(repo) + "\n"
        + "    revision: " + revision + "\n"
        + "    subdirectory: pkg\n"
    )
    (dir_path / "packages.yml").write_text(text)
    return dir_path


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_ac_pkg_003_git_package_install(tmp_path):
    project_config = _load_project_config()
    repo, v1 = _make_repo(tmp_path)

    shop_dir = _make_project(tmp_path / "shop", repo, "v1")
    project = project_config.load_project(str(shop_dir))

    installed = package_manager.install(project)
    matches = [p for p in installed if field(p, "name") == "gitdims"]
    assert len(matches) == 1
    pkg = matches[0]

    dest = shop_dir / "dmt_packages" / "gitdims"
    assert dest.is_dir()
    assert (dest / "content.txt").read_text() == "v1\n"
    assert (dest / "dmt_project.yml").is_file()
    assert not (dest / ".git").exists()

    assert field(pkg, "commit") == v1

    with pytest.raises(dataclasses.FrozenInstanceError):
        pkg.commit = "0" * 40

    sha = hashlib.sha256((shop_dir / "packages.yml").read_bytes()).hexdigest()
    expected = (
        "packages_sha256: " + sha + "\n"
        + "packages:\n"
        + "- git: " + str(repo) + "\n"
        + "  revision: v1\n"
        + "  subdirectory: pkg\n"
        + "  commit: " + v1 + "\n"
    )
    assert (shop_dir / "package-lock.yml").read_text() == expected

    bad_dir = _make_project(tmp_path / "shop_bad", repo, "nope")
    bad_project = project_config.load_project(str(bad_dir))
    with pytest.raises(package_manager.PackageError):
        package_manager.install(bad_project)