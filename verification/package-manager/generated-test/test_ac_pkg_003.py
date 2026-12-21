# hotdocs-criterion: sha256:f273507736eea925b4682c3092f50423551161cd6fb1b4e5eeb2b2b7e9c3220f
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
    path = base / "project_config.py" if (base / "project_config.py").is_file() else base / "project_config" / "__init__.py"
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
    env.update({
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_CONFIG_NOSYSTEM": "1",
    })
    result = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false",
         "-c", "init.defaultBranch=main"] + list(args),
        cwd=str(cwd), env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def _make_repo(root):
    repo = root / "gitrepo"
    pkg = repo / "pkg"
    (pkg / "models").mkdir(parents=True)
    _git(repo, "init")
    (pkg / "dmt_project.yml").write_text("name: gitdims\nconfig-version: 1\n")
    (pkg / "models" / "marker.txt").write_text("version-one\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "v1")
    _git(repo, "tag", "v1")
    v1 = _git(repo, "rev-parse", "HEAD")
    (pkg / "models" / "marker.txt").write_text("version-two\n")
    (pkg / "models" / "only_in_v2.txt").write_text("new\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "v2")
    _git(repo, "tag", "v2")
    v2 = _git(repo, "rev-parse", "HEAD")
    assert v1 != v2
    return repo, v1


def _make_shop(root, dirname, location, revision):
    shop = root / dirname
    shop.mkdir()
    (shop / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    packages_text = (
        "packages:\n"
        "  - git: " + location + "\n"
        "    revision: " + revision + "\n"
        "    subdirectory: pkg\n"
    )
    (shop / "packages.yml").write_text(packages_text)
    return shop


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_ac_pkg_003(tmp_path):
    root = tmp_path.resolve()
    repo, v1_commit = _make_repo(root)
    location = str(repo)

    project_config = _load_project_config()

    shop = _make_shop(root, "shop", location, "v1")
    project = project_config.load_project(str(shop))

    installed = package_manager.install(project)
    matches = [p for p in installed if field(p, "name") == "gitdims"]
    assert len(matches) == 1
    pkg = matches[0]

    # Installed content is v1's subdirectory content.
    dest = shop / "dmt_packages" / "gitdims"
    assert dest.is_dir()
    assert (dest / "dmt_project.yml").read_text() == "name: gitdims\nconfig-version: 1\n"
    assert (dest / "models" / "marker.txt").read_text() == "version-one\n"
    assert not (dest / "models" / "only_in_v2.txt").exists()
    assert not (dest / ".git").exists()

    # Commit is the v1 commit hash.
    assert field(pkg, "commit") == v1_commit

    # InstalledPackage is frozen.
    with pytest.raises(dataclasses.FrozenInstanceError):
        pkg.commit = "0" * 40

    # Lock file content is exact.
    sha = hashlib.sha256((shop / "packages.yml").read_bytes()).hexdigest()
    expected_lock = (
        "packages_sha256: " + sha + "\n"
        "packages:\n"
        "- git: " + location + "\n"
        "  revision: v1\n"
        "  subdirectory: pkg\n"
        "  commit: " + v1_commit + "\n"
    )
    assert (shop / "package-lock.yml").read_text() == expected_lock

    # An unknown revision raises PackageError.
    bad_shop = _make_shop(root, "shop_bad", location, "nope")
    bad_project = project_config.load_project(str(bad_shop))
    with pytest.raises(package_manager.PackageError):
        package_manager.install(bad_project)