"""Package manager: installs dmt packages declared in packages.yml."""

import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass

import yaml

_ALLOWED_KEYS = ("local", "git", "revision", "subdirectory")
_LOCAL_IGNORE = (".git", "target", "dmt_packages")
_GIT_IGNORE = (".git",)
_GIT_TIMEOUT = 300

_DEP_CACHE = {}


class PackageError(Exception):
    pass


@dataclass(frozen=True)
class PackageSpec:
    kind: str
    location: str
    revision: object = None
    subdirectory: str = None


@dataclass(frozen=True)
class InstalledPackage:
    name: str
    kind: str
    location: str
    revision: object
    commit: str
    path: str


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _redact(text):
    return re.sub(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/@\s]+@", r"\1", text)


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def _load_project_config(repo_root):
    dep_dir = os.path.join(repo_root, "gen", "project-config") if repo_root else None
    if dep_dir is None or not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", "project-config")
    file_path = os.path.join(dep_dir, "project_config.py")
    module = _DEP_CACHE.get(file_path)
    if module is None:
        spec = importlib.util.spec_from_file_location("project_config", file_path)
        module = importlib.util.module_from_spec(spec)
        sys.modules["project_config"] = module
        spec.loader.exec_module(module)
        _DEP_CACHE[file_path] = module
    return module


def read_packages(project):
    path = os.path.join(_get(project, "project_dir"), "packages.yml")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict) or not isinstance(data.get("packages"), list):
        raise PackageError(f"{path}: top level must be a mapping with a 'packages' list")
    specs = []
    for index, entry in enumerate(data["packages"]):
        where = f"{path}: packages entry {index}"
        if not isinstance(entry, dict) or set(entry) - set(_ALLOWED_KEYS):
            raise PackageError(
                f"{where}: must be a mapping with keys among local, git, revision, subdirectory"
            )
        if ("local" in entry) == ("git" in entry):
            raise PackageError(f"{where}: must have exactly one of 'local' and 'git'")
        if "local" in entry:
            specs.append(PackageSpec("local", entry["local"], None, None))
            continue
        if "revision" not in entry:
            raise PackageError(f"{where}: git package has no 'revision'")
        specs.append(
            PackageSpec("git", entry["git"], entry["revision"], entry.get("subdirectory"))
        )
    return specs


def _run_git(args, location, cwd=None):
    result = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, timeout=_GIT_TIMEOUT
    )
    if result.returncode != 0:
        raise PackageError(
            _redact(f"git {args[0]} failed for {location}: {result.stderr.strip()}")
        )
    return result.stdout


def _place(spec, src, identity, commit, ignore, ctx):
    if not os.path.isfile(os.path.join(src, "dmt_project.yml")):
        raise PackageError(_redact(f"{spec.location}: package source has no dmt_project.yml"))
    pkg_project = ctx["load_project"](src)
    name = _get(pkg_project, "name")
    if name == ctx["root_name"]:
        raise PackageError(
            _redact(
                f"package {name!r} at {spec.location} has the same name as the root "
                f"project at {ctx['root_dir']}"
            )
        )
    if name in ctx["seen"]:
        if ctx["seen"][name][0] == identity:
            return
        raise PackageError(
            _redact(
                f"package {name!r} is declared from two locations: "
                f"{ctx['seen'][name][1]} and {spec.location}"
            )
        )
    ctx["seen"][name] = (identity, spec.location)
    shutil.copytree(
        src, os.path.join(ctx["staging"], name), ignore=shutil.ignore_patterns(*ignore)
    )
    ctx["installed"].append(
        InstalledPackage(
            name,
            spec.kind,
            spec.location,
            spec.revision,
            commit,
            os.path.join(ctx["install_path"], name),
        )
    )
    _install_specs(read_packages(pkg_project), src, ctx, {})


def _install_one(spec, base_dir, ctx, locked):
    if spec.kind == "local":
        src = os.path.normpath(os.path.join(base_dir, spec.location))
        _place(spec, src, src, None, _LOCAL_IGNORE, ctx)
        return None
    clone_dir = tempfile.mkdtemp(prefix="dmt-git-")
    try:
        _run_git(["clone", spec.location, clone_dir], spec.location)
        ref = locked.get((spec.location, spec.revision, spec.subdirectory), spec.revision)
        _run_git(["checkout", str(ref)], spec.location, cwd=clone_dir)
        commit = _run_git(["rev-parse", "HEAD"], spec.location, cwd=clone_dir).strip()
        src = os.path.normpath(os.path.join(clone_dir, spec.subdirectory or ""))
        _place(spec, src, spec.location, commit, _GIT_IGNORE, ctx)
    finally:
        shutil.rmtree(clone_dir, ignore_errors=True)
    return commit


def _install_specs(specs, base_dir, ctx, locked):
    return [_install_one(spec, base_dir, ctx, locked) for spec in specs]


def _read_bytes(path):
    if not os.path.isfile(path):
        return b""
    with open(path, "rb") as fh:
        return fh.read()


def install(project, *, upgrade=False, repo_root=None):
    load_project = _get(_load_project_config(repo_root), "load_project")
    project_dir = os.path.abspath(_get(project, "project_dir"))
    install_path = os.path.join(project_dir, _get(project, "packages_install_path"))
    packages_file = os.path.join(project_dir, "packages.yml")
    lock_file = os.path.join(project_dir, "package-lock.yml")

    specs = read_packages(project)
    sha = hashlib.sha256(_read_bytes(packages_file)).hexdigest()

    locked = {}
    if os.path.isfile(lock_file) and not upgrade:
        with open(lock_file, encoding="utf-8") as fh:
            lock = yaml.safe_load(fh)
        if lock["packages_sha256"] == sha:
            locked = {
                (e["git"], e["revision"], e.get("subdirectory")): e["commit"]
                for e in lock["packages"]
            }

    parent = os.path.dirname(install_path)
    os.makedirs(parent, exist_ok=True)
    staging = tempfile.mkdtemp(prefix=".dmt-packages-", dir=parent)
    ctx = {
        "load_project": load_project,
        "root_name": _get(project, "name"),
        "root_dir": project_dir,
        "staging": staging,
        "install_path": install_path,
        "seen": {},
        "installed": [],
    }
    backup = None
    try:
        commits = _install_specs(specs, project_dir, ctx, locked)
        if os.path.exists(install_path):
            backup = staging + ".old"
            os.rename(install_path, backup)
        os.rename(staging, install_path)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    if backup:
        shutil.rmtree(backup, ignore_errors=True)

    lock_entries = [
        {
            "git": spec.location,
            "revision": spec.revision,
            "subdirectory": spec.subdirectory,
            "commit": commit,
        }
        for spec, commit in zip(specs, commits)
        if spec.kind == "git"
    ]
    with open(lock_file, "w", encoding="utf-8") as fh:
        yaml.safe_dump({"packages_sha256": sha, "packages": lock_entries}, fh, sort_keys=False)
    return ctx["installed"]


def clean(project):
    path = os.path.join(_get(project, "project_dir"), _get(project, "packages_install_path"))
    if os.path.exists(path):
        shutil.rmtree(path)
