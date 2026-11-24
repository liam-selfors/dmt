"""Package manager: installs the dmt packages a project declares in packages.yml.

Local and git packages are installed transitively into the project's
packages install path, every git package of the root project is pinned to
an exact commit in package-lock.yml, and the install directory is replaced
atomically.
"""

import dataclasses
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

_PACKAGES_FILE = "packages.yml"
_LOCK_FILE = "package-lock.yml"
_PROJECT_FILE = "dmt_project.yml"
_ENTRY_KEYS = ("local", "git", "revision", "subdirectory")
_LOCAL_EXCLUDED = frozenset({".git", "target", "dmt_packages"})
_GIT_EXCLUDED = frozenset({".git"})
_GIT_TIMEOUT = 300
_USERINFO = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/@\s]*@")


class PackageError(Exception):
    pass


@dataclasses.dataclass(frozen=True)
class PackageSpec:
    kind: str
    location: str
    revision: str
    subdirectory: str


@dataclasses.dataclass(frozen=True)
class InstalledPackage:
    name: str
    kind: str
    location: str
    revision: str
    commit: str
    path: str


def _get(obj, key):
    return obj[key] if isinstance(obj, dict) else getattr(obj, key)


def _tool_root():
    directory = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(directory) != "gen" and os.path.dirname(directory) != directory:
        directory = os.path.dirname(directory)
    return os.path.dirname(directory)


def _dependency_dir(repo_root, slug):
    rel = os.path.join("gen", slug)
    if repo_root is not None:
        candidate = os.path.join(repo_root, rel)
        if os.path.isdir(candidate):
            return candidate
    return os.path.join(_tool_root(), rel)


def _load_dependency(repo_root, slug, module_name):
    base = _dependency_dir(repo_root, slug)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(module_name)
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


def _redact(text):
    return _USERINFO.sub(r"\1", text)


def _install_path(project):
    return os.path.join(_get(project, "project_dir"), _get(project, "packages_install_path"))


def read_packages(project):
    path = os.path.join(_get(project, "project_dir"), _PACKAGES_FILE)
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict) or not isinstance(data.get("packages"), list):
        raise PackageError(f"{path}: the top level must be a mapping with a 'packages' list")
    specs = []
    for index, entry in enumerate(data["packages"]):
        where = f"{path}: entry {index}"
        if not isinstance(entry, dict):
            raise PackageError(f"{where}: an entry must be a mapping")
        unknown = [key for key in entry if key not in _ENTRY_KEYS]
        if unknown:
            raise PackageError(f"{where}: unknown key {unknown[0]!r}")
        if ("local" in entry) == ("git" in entry):
            raise PackageError(f"{where}: an entry must have exactly one of 'local' and 'git'")
        if "local" in entry:
            specs.append(PackageSpec("local", entry["local"], None, None))
            continue
        if "revision" not in entry:
            raise PackageError(f"{where}: a git entry requires 'revision'")
        specs.append(PackageSpec("git", entry["git"], entry["revision"], entry.get("subdirectory")))
    return specs


def _git(args, cwd, display):
    result = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, timeout=_GIT_TIMEOUT
    )
    if result.returncode != 0:
        raise PackageError(
            _redact(f"git {args[0]} failed for {display}: {result.stderr.strip()}")
        )
    return result.stdout


def _ignore(excluded):
    def ignore(directory, names):
        return [
            name for name in names
            if name in excluded and os.path.isdir(os.path.join(directory, name))
        ]
    return ignore


def _read_bytes(path):
    if not os.path.isfile(path):
        return b""
    with open(path, "rb") as fh:
        return fh.read()


def _replace(staging, install_path):
    if os.path.exists(install_path):
        backup = staging + ".old"
        os.rename(install_path, backup)
        os.rename(staging, install_path)
        shutil.rmtree(backup)
    else:
        os.rename(staging, install_path)


def install(project, *, upgrade=False, repo_root=None):
    project_config = _load_dependency(repo_root, "project-config", "project_config")
    project_dir = _get(project, "project_dir")
    install_path = os.path.abspath(_install_path(project))
    lock_path = os.path.join(project_dir, _LOCK_FILE)
    specs = read_packages(project)
    digest = hashlib.sha256(_read_bytes(os.path.join(project_dir, _PACKAGES_FILE))).hexdigest()

    lock_commits = None
    if not upgrade and os.path.isfile(lock_path):
        with open(lock_path, encoding="utf-8") as fh:
            lock = yaml.safe_load(fh)
        if lock.get("packages_sha256") == digest:
            lock_commits = [entry["commit"] for entry in lock["packages"]]

    parent = os.path.dirname(install_path)
    os.makedirs(parent, exist_ok=True)
    staging = tempfile.mkdtemp(prefix=f".{os.path.basename(install_path)}-", dir=parent)
    work = tempfile.mkdtemp(prefix="dmt-git-")

    installed = []
    names = {_get(project, "name"): project_dir}
    seen = {}

    def visit(spec, base_dir, locked_commit):
        if spec.kind == "local":
            source = os.path.normpath(os.path.join(base_dir, spec.location))
            key = ("local", source)
            if key in seen:
                return seen[key]
            display = f"{spec.location} ({source})"
            commit = None
            excluded = _LOCAL_EXCLUDED
        else:
            key = ("git", spec.location, spec.subdirectory)
            if key in seen:
                return seen[key]
            display = _redact(spec.location)
            checkout = tempfile.mkdtemp(dir=work)
            _git(["clone", spec.location, checkout], base_dir, display)
            _git(["checkout", str(locked_commit or spec.revision)], checkout, display)
            commit = _git(["rev-parse", "HEAD"], checkout, display).strip()
            source = os.path.join(checkout, spec.subdirectory or "")
            excluded = _GIT_EXCLUDED
        if not os.path.isfile(os.path.join(source, _PROJECT_FILE)):
            raise PackageError(f"{display}: the package has no {_PROJECT_FILE}")
        config = project_config.load_project(source)
        name = _get(config, "name")
        if name in names:
            raise PackageError(
                f"package {name!r} is declared from both {names[name]} and {display}"
            )
        names[name] = display
        seen[key] = commit
        shutil.copytree(source, os.path.join(staging, name), ignore=_ignore(excluded))
        installed.append(InstalledPackage(
            name, spec.kind, spec.location, spec.revision, commit,
            os.path.join(install_path, name),
        ))
        for child in read_packages(config):
            visit(child, source, None)
        return commit

    lock_entries = []
    try:
        git_index = 0
        for spec in specs:
            if spec.kind == "local":
                visit(spec, project_dir, None)
                continue
            locked = lock_commits[git_index] if lock_commits is not None else None
            git_index += 1
            commit = visit(spec, project_dir, locked)
            lock_entries.append({
                "git": spec.location,
                "revision": spec.revision,
                "subdirectory": spec.subdirectory,
                "commit": commit,
            })
        _replace(staging, install_path)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)

    with open(lock_path, "w", encoding="utf-8") as fh:
        fh.write(yaml.safe_dump(
            {"packages_sha256": digest, "packages": lock_entries}, sort_keys=False
        ))
    return installed


def clean(project):
    path = _install_path(project)
    if os.path.isdir(path):
        shutil.rmtree(path)
