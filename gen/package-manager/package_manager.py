"""Package manager: installs the dmt packages a project declares in packages.yml."""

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

_ENTRY_KEYS = {"local", "git", "revision", "subdirectory"}
_LOCAL_EXCLUDES = (".git", "target", "dmt_packages")
_GIT_EXCLUDES = (".git",)
_USERINFO = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*://)[^/@\s]*@")


class PackageError(Exception):
    pass


@dataclasses.dataclass(frozen=True)
class PackageSpec:
    kind: str
    location: str
    revision: object = None
    subdirectory: object = None


@dataclasses.dataclass(frozen=True)
class InstalledPackage:
    name: str
    kind: str
    location: str
    revision: object
    commit: object
    path: str


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key)


def _redact(text):
    return _USERINFO.sub(r"\1", text)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_dependency(repo_root, slug, module_name):
    rel = os.path.join("gen", slug)
    if repo_root and os.path.isdir(os.path.join(repo_root, rel)):
        base = os.path.join(repo_root, rel)
    else:
        base = os.path.join(_tool_root(), rel)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(path)]
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def read_packages(project):
    path = os.path.join(_get(project, "project_dir"), "packages.yml")
    if not os.path.isfile(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict) or not isinstance(data.get("packages"), list):
        raise PackageError(f"{path}: top level must be a mapping with a 'packages' list")
    specs = []
    for index, entry in enumerate(data["packages"]):
        unknown = sorted(set(entry) - _ENTRY_KEYS)
        if unknown:
            raise PackageError(f"{path}: entry {index}: unknown key(s) {', '.join(unknown)}")
        if ("local" in entry) == ("git" in entry):
            raise PackageError(f"{path}: entry {index}: must have exactly one of 'local' and 'git'")
        if "local" in entry:
            specs.append(PackageSpec("local", entry["local"], None, None))
        else:
            if "revision" not in entry:
                raise PackageError(f"{path}: entry {index}: git package lacks 'revision'")
            specs.append(
                PackageSpec("git", entry["git"], entry["revision"], entry.get("subdirectory"))
            )
    return specs


def _git(args, location, cwd=None):
    result = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, timeout=300
    )
    if result.returncode != 0:
        raise PackageError(
            _redact(f"git {args[0]} failed for {location}: {result.stderr.strip()}")
        )
    return result.stdout.strip()


def _ignore(excluded):
    def ignore(directory, names):
        return [
            n for n in names
            if n in excluded and os.path.isdir(os.path.join(directory, n))
        ]
    return ignore


def install(project, *, upgrade=False, repo_root=None):
    pc = _load_dependency(repo_root, "project-config", "project_config")
    project_dir = _get(project, "project_dir")
    root_name = _get(project, "name")
    install_path = os.path.normpath(
        os.path.join(project_dir, _get(project, "packages_install_path"))
    )
    packages_file = os.path.join(project_dir, "packages.yml")
    lock_path = os.path.join(project_dir, "package-lock.yml")

    specs = read_packages(project)
    raw = b""
    if os.path.isfile(packages_file):
        with open(packages_file, "rb") as f:
            raw = f.read()
    sha = hashlib.sha256(raw).hexdigest()

    locked = {}
    if not upgrade and os.path.isfile(lock_path):
        with open(lock_path, "r", encoding="utf-8") as f:
            lock = yaml.safe_load(f)
        if lock.get("packages_sha256") == sha:
            locked = {
                (e["git"], e["revision"], e.get("subdirectory")): e["commit"]
                for e in lock.get("packages") or []
            }

    parent = os.path.dirname(install_path)
    os.makedirs(parent, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".dmt-packages-", dir=parent)
    installed = []
    seen = {}

    def place(src, display, key, spec, commit, excluded):
        if not os.path.isfile(os.path.join(src, "dmt_project.yml")):
            raise PackageError(f"{display}: package has no dmt_project.yml")
        cfg = pc.load_project(src)
        name = _get(cfg, "name")
        if name == root_name:
            raise PackageError(
                f"package {name!r} at {display} has the same name as the root project at {project_dir}"
            )
        if name in seen:
            if seen[name][0] != key:
                raise PackageError(
                    f"two packages named {name!r}: {seen[name][1]} and {display}"
                )
            return
        seen[name] = (key, display)
        shutil.copytree(src, os.path.join(tmp, name), ignore=_ignore(excluded))
        installed.append(
            InstalledPackage(
                name, spec.kind, spec.location, spec.revision, commit,
                os.path.join(install_path, name),
            )
        )
        for sub in read_packages(cfg):
            visit(sub, _get(cfg, "project_dir"), sub.revision)

    def visit(spec, base_dir, ref):
        if spec.kind == "local":
            display = os.path.join(base_dir, spec.location)
            place(display, display, ("local", os.path.realpath(display)), spec, None,
                  _LOCAL_EXCLUDES)
            return None
        clone = tempfile.mkdtemp(prefix="dmt-git-")
        try:
            _git(["clone", "--quiet", "--", spec.location, clone], spec.location)
            _git(["checkout", "--quiet", ref], spec.location, cwd=clone)
            commit = _git(["rev-parse", "HEAD"], spec.location, cwd=clone)
            src = os.path.join(clone, spec.subdirectory or "")
            place(src, _redact(spec.location), ("git", spec.location, spec.subdirectory),
                  spec, commit, _GIT_EXCLUDES)
            return commit
        finally:
            shutil.rmtree(clone, ignore_errors=True)

    try:
        commits = {}
        for index, spec in enumerate(specs):
            ref = locked.get((spec.location, spec.revision, spec.subdirectory), spec.revision)
            commits[index] = visit(spec, project_dir, ref)
        old = tmp + ".old"
        if os.path.isdir(install_path):
            os.replace(install_path, old)
        os.replace(tmp, install_path)
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    entries = [
        {
            "git": spec.location,
            "revision": spec.revision,
            "subdirectory": spec.subdirectory,
            "commit": commits[index],
        }
        for index, spec in enumerate(specs)
        if spec.kind == "git"
    ]
    with open(lock_path, "w", encoding="utf-8") as f:
        yaml.safe_dump({"packages_sha256": sha, "packages": entries}, f, sort_keys=False)
    return installed


def clean(project):
    install_path = os.path.join(
        _get(project, "project_dir"), _get(project, "packages_install_path")
    )
    if os.path.isdir(install_path):
        shutil.rmtree(install_path)
