"""Package manager: installs the dmt packages a project declares in packages.yml."""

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

PACKAGES_FILE = "packages.yml"
LOCK_FILE = "package-lock.yml"
PROJECT_FILE = "dmt_project.yml"
GIT_TIMEOUT = 300
_ENTRY_KEYS = ("local", "git", "revision", "subdirectory")
_LOCAL_EXCLUDES = frozenset((".git", "target", "dmt_packages"))
_GIT_EXCLUDES = frozenset((".git",))
_USERINFO_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*://)[^/@\s]+@")


class PackageError(Exception):
    pass


@dataclass(frozen=True)
class PackageSpec:
    kind: str
    location: str
    revision: object
    subdirectory: object


@dataclass(frozen=True)
class InstalledPackage:
    name: str
    kind: str
    location: str
    revision: object
    commit: object
    path: str


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _redact(text):
    return _USERINFO_RE.sub(r"\1", text)


def _error(message):
    return PackageError(_redact(message))


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_dep(repo_root, slug, modname):
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(modname, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def read_packages(project):
    project_dir = _get(project, "project_dir")
    path = os.path.join(project_dir, PACKAGES_FILE)
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)
    if not isinstance(doc, dict) or not isinstance(doc.get("packages"), list):
        raise _error(f"{path}: the top level must be a mapping with a 'packages' list")
    specs = []
    for index, entry in enumerate(doc["packages"]):
        entry = entry if isinstance(entry, dict) else {}
        unknown = [key for key in entry if key not in _ENTRY_KEYS]
        if unknown:
            raise _error(f"{path}: packages[{index}]: unknown key {unknown[0]!r}")
        if ("local" in entry) == ("git" in entry):
            raise _error(f"{path}: packages[{index}]: must have exactly one of 'local' or 'git'")
        if "local" in entry:
            specs.append(PackageSpec("local", entry["local"], None, None))
            continue
        if "revision" not in entry:
            raise _error(f"{path}: packages[{index}]: a git package requires 'revision'")
        specs.append(PackageSpec("git", entry["git"], entry["revision"], entry.get("subdirectory")))
    return specs


def _git(args, cwd, url):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT,
    )
    if result.returncode != 0:
        raise _error(f"git {args[0]} failed for {url}: {result.stderr.strip()}")
    return result.stdout


def _ignore(excluded):
    def ignore(directory, names):
        return [n for n in names if n in excluded and os.path.isdir(os.path.join(directory, n))]

    return ignore


class _State:
    def __init__(self, pc, staging, install_dir, root_name, root_dir):
        self.pc = pc
        self.staging = staging
        self.install_dir = install_dir
        self.root_name = root_name
        self.root_dir = root_dir
        self.seen = {}
        self.names = {}
        self.installed = []


def _place(spec, src, location, commit, state, excluded):
    if not os.path.isfile(os.path.join(src, PROJECT_FILE)):
        raise _error(f"{location}: package has no {PROJECT_FILE}")
    config = state.pc.load_project(src)
    name = _get(config, "name")
    if name == state.root_name:
        raise _error(
            f"package {name!r} from {location} has the same name as the root project at {state.root_dir}"
        )
    if name in state.names:
        raise _error(f"package {name!r} is declared from two locations: {state.names[name]} and {location}")
    state.names[name] = location
    shutil.copytree(src, os.path.join(state.staging, name), ignore=_ignore(excluded))
    state.installed.append(
        InstalledPackage(
            name,
            spec.kind,
            spec.location,
            spec.revision,
            commit,
            os.path.join(state.install_dir, name),
        )
    )
    for sub in read_packages(config):
        _install_one(sub, src, state, None)


def _install_one(spec, base_dir, state, pin):
    if spec.kind == "local":
        src = os.path.normpath(os.path.join(base_dir, spec.location))
        key = ("local", src, None)
        if key in state.seen:
            return None
        state.seen[key] = None
        _place(spec, src, src, None, state, _LOCAL_EXCLUDES)
        return None
    url = spec.location
    key = ("git", url, spec.subdirectory)
    if key in state.seen:
        return state.seen[key]
    with tempfile.TemporaryDirectory() as tmp:
        clone = os.path.join(tmp, "repo")
        _git(["clone", "--quiet", url, clone], None, url)
        _git(["checkout", "--quiet", pin or spec.revision], clone, url)
        commit = _git(["rev-parse", "HEAD"], clone, url).strip()
        state.seen[key] = commit
        src = os.path.join(clone, spec.subdirectory or "")
        _place(spec, src, url, commit, state, _GIT_EXCLUDES)
    return commit


def install(project, *, upgrade=False, repo_root=None):
    pc = _load_dep(repo_root, "project-config", "project_config")
    project_dir = os.path.abspath(_get(project, "project_dir"))
    specs = read_packages(project)

    packages_path = os.path.join(project_dir, PACKAGES_FILE)
    data = b""
    if os.path.exists(packages_path):
        with open(packages_path, "rb") as fh:
            data = fh.read()
    sha = hashlib.sha256(data).hexdigest()

    lock_path = os.path.join(project_dir, LOCK_FILE)
    locked = []
    if not upgrade and os.path.exists(lock_path):
        with open(lock_path, "r", encoding="utf-8") as fh:
            lock = yaml.safe_load(fh)
        if lock["packages_sha256"] == sha:
            locked = lock["packages"]

    install_dir = os.path.join(project_dir, _get(project, "packages_install_path"))
    parent = os.path.dirname(install_dir)
    os.makedirs(parent, exist_ok=True)
    prefix = "." + os.path.basename(install_dir) + "-"
    staging = tempfile.mkdtemp(prefix=prefix, dir=parent)
    state = _State(pc, staging, install_dir, _get(project, "name"), project_dir)

    lock_entries = []
    try:
        git_index = 0
        for spec in specs:
            pin = None
            if spec.kind == "git":
                pin = locked[git_index]["commit"] if locked else None
                git_index += 1
            commit = _install_one(spec, project_dir, state, pin)
            if spec.kind == "git":
                lock_entries.append(
                    {
                        "git": spec.location,
                        "revision": spec.revision,
                        "subdirectory": spec.subdirectory,
                        "commit": commit,
                    }
                )
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    if os.path.exists(install_dir):
        old = staging + ".old"
        os.rename(install_dir, old)
        os.rename(staging, install_dir)
        shutil.rmtree(old)
    else:
        os.rename(staging, install_dir)

    with open(lock_path, "w", encoding="utf-8") as fh:
        yaml.safe_dump({"packages_sha256": sha, "packages": lock_entries}, fh, sort_keys=False)

    return state.installed


def clean(project):
    path = os.path.join(_get(project, "project_dir"), _get(project, "packages_install_path"))
    if os.path.exists(path):
        shutil.rmtree(path)
