"""dmt package manager: installs packages declared in packages.yml."""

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

_GIT_TIMEOUT = 300
_LOCAL_EXCLUDES = (".git", "target", "dmt_packages")
_GIT_EXCLUDES = (".git",)
_ENTRY_KEYS = {"local": {"local"}, "git": {"git", "revision", "subdirectory"}}


def _redact(text):
    return re.sub(r"(?<=://)[^/@\s]+@", "", str(text))


class PackageError(Exception):
    def __init__(self, message):
        super().__init__(_redact(message))


@dataclass(frozen=True)
class PackageSpec:
    kind: str
    location: str
    revision: str = None
    subdirectory: str = None


@dataclass(frozen=True)
class InstalledPackage:
    name: str
    kind: str
    location: str
    revision: str
    commit: str
    path: str


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


# ---------------------------------------------------------------- dependency loading


def _tool_root():
    cur = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _load_dependency(repo_root, slug, module_name):
    base = None
    if repo_root is not None and os.path.isdir(os.path.join(repo_root, "gen", slug)):
        base = os.path.join(repo_root, "gen", slug)
    else:
        base = os.path.join(_tool_root() or repo_root or "", "gen", slug)
    pkg_init = os.path.join(base, module_name, "__init__.py")
    if os.path.isfile(pkg_init):
        path, search = pkg_init, [os.path.dirname(pkg_init)]
    else:
        path, search = os.path.join(base, module_name + ".py"), None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- packages.yml


def read_packages(project):
    path = os.path.join(_get(project, "project_dir"), "packages.yml")
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict) or not isinstance(data.get("packages"), list):
        raise PackageError(f"{path}: top level must be a mapping with a 'packages' list")
    specs = []
    for i, entry in enumerate(data["packages"]):
        where = f"{path}: packages[{i}]"
        if not isinstance(entry, dict) or ("local" in entry) == ("git" in entry):
            raise PackageError(f"{where}: entry must have exactly one of 'local' and 'git'")
        kind = "local" if "local" in entry else "git"
        unknown = [k for k in entry if k not in _ENTRY_KEYS[kind]]
        if unknown:
            raise PackageError(f"{where}: unknown key '{unknown[0]}'")
        if kind == "git":
            if "revision" not in entry:
                raise PackageError(f"{where}: git entry lacks 'revision'")
            specs.append(PackageSpec("git", entry["git"], entry["revision"], entry.get("subdirectory")))
        else:
            specs.append(PackageSpec("local", entry["local"], None, None))
    return specs


# ---------------------------------------------------------------- install


def _git(args, location):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(
        ["git"] + args, capture_output=True, text=True, env=env, timeout=_GIT_TIMEOUT
    )
    if result.returncode != 0:
        raise PackageError(f"git {args[0] if args[0] != '-C' else args[2]} failed for {location}: {result.stderr.strip()}")
    return result.stdout


def _ignore(names_to_skip):
    def ignore(directory, names):
        return [n for n in names if n in names_to_skip and os.path.isdir(os.path.join(directory, n))]
    return ignore


def _lock_key(spec):
    return (spec.location, spec.revision, spec.subdirectory)


def install(project, *, upgrade=False, repo_root=None):
    pc = _load_dependency(repo_root, "project-config", "project_config")
    project_dir = _get(project, "project_dir")
    root_name = _get(project, "name")
    install_path = os.path.join(project_dir, _get(project, "packages_install_path"))
    packages_yml = os.path.join(project_dir, "packages.yml")
    lock_path = os.path.join(project_dir, "package-lock.yml")

    root_specs = read_packages(project)
    raw = b""
    if os.path.exists(packages_yml):
        with open(packages_yml, "rb") as fh:
            raw = fh.read()
    sha = hashlib.sha256(raw).hexdigest()

    locked = {}
    if os.path.exists(lock_path) and not upgrade:
        with open(lock_path, "r", encoding="utf-8") as fh:
            lock = yaml.safe_load(fh) or {}
        if lock.get("packages_sha256") == sha:
            for e in lock.get("packages") or []:
                locked[(e.get("git"), e.get("revision"), e.get("subdirectory"))] = e.get("commit")

    parent = os.path.dirname(os.path.abspath(install_path))
    os.makedirs(parent, exist_ok=True)
    base = os.path.basename(os.path.abspath(install_path))
    staging = tempfile.mkdtemp(prefix=f".{base}.tmp-", dir=parent)
    workdir = tempfile.mkdtemp(prefix="dmt-deps-")

    installed = []
    seen = {}        # source key -> commit
    by_name = {}     # name -> display location
    counter = [0]

    def process(specs, base_dir, use_lock):
        for spec in specs:
            if spec.kind == "local":
                src = os.path.normpath(os.path.join(base_dir, spec.location))
                key = ("local", src, None)
                display = src
            else:
                key = ("git", spec.location, spec.subdirectory)
                display = spec.location + (f" ({spec.subdirectory})" if spec.subdirectory else "")
            if key in seen:
                continue
            commit = None
            if spec.kind == "git":
                counter[0] += 1
                clone = os.path.join(workdir, str(counter[0]))
                _git(["clone", "--quiet", spec.location, clone], spec.location)
                ref = locked.get(_lock_key(spec)) if use_lock else None
                _git(["-C", clone, "checkout", "--quiet", ref or spec.revision], spec.location)
                commit = _git(["-C", clone, "rev-parse", "HEAD"], spec.location).strip()
                src = os.path.join(clone, spec.subdirectory) if spec.subdirectory else clone
            seen[key] = commit
            if not os.path.isfile(os.path.join(src, "dmt_project.yml")):
                raise PackageError(f"{display}: package has no dmt_project.yml")
            pkg_project = pc.load_project(src)
            name = _get(pkg_project, "name")
            if name == root_name:
                raise PackageError(
                    f"package '{name}' at {display} is named like the root project at {project_dir}"
                )
            if name in by_name:
                raise PackageError(
                    f"two packages named '{name}': {by_name[name]} and {display}"
                )
            by_name[name] = display
            excludes = _LOCAL_EXCLUDES if spec.kind == "local" else _GIT_EXCLUDES
            shutil.copytree(src, os.path.join(staging, name), ignore=_ignore(excludes))
            installed.append(
                InstalledPackage(
                    name, spec.kind, spec.location, spec.revision, commit,
                    os.path.join(os.path.abspath(install_path), name),
                )
            )
            process(read_packages(pkg_project), src, False)

    try:
        process(root_specs, project_dir, True)
        if os.path.exists(install_path):
            backup = tempfile.mkdtemp(prefix=f".{base}.old-", dir=parent)
            os.rmdir(backup)
            os.rename(install_path, backup)
            os.rename(staging, install_path)
            shutil.rmtree(backup)
        else:
            os.rename(staging, install_path)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    lock_entries = [
        {
            "git": s.location,
            "revision": s.revision,
            "subdirectory": s.subdirectory,
            "commit": seen[("git", s.location, s.subdirectory)],
        }
        for s in root_specs
        if s.kind == "git"
    ]
    with open(lock_path, "w", encoding="utf-8") as fh:
        yaml.safe_dump({"packages_sha256": sha, "packages": lock_entries}, fh, sort_keys=False)
    return installed


# ---------------------------------------------------------------- clean


def clean(project):
    path = os.path.join(_get(project, "project_dir"), _get(project, "packages_install_path"))
    if os.path.exists(path):
        shutil.rmtree(path)
