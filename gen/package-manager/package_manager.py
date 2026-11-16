"""Package manager: installs dmt packages declared in packages.yml."""

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from dataclasses import dataclass

PACKAGES_FILE = "packages.yml"
LOCK_FILE = "package-lock.yml"
PROJECT_FILE = "dmt_project.yml"
GIT_TIMEOUT = 300
_ENTRY_KEYS = {"local", "git", "revision", "subdirectory"}
_USERINFO_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*://)[^/\s@]+@")


class PackageError(Exception):
    pass


@dataclass(frozen=True)
class PackageSpec:
    kind: str
    location: str
    revision: object = None
    subdirectory: object = None


@dataclass(frozen=True)
class InstalledPackage:
    name: str
    kind: str
    location: str
    revision: object
    commit: object
    path: str


# ---------------------------------------------------------------------------
# helpers


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _redact(text):
    return _USERINFO_RE.sub(r"\1", text)


def _err(message):
    return PackageError(_redact(message))


def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        current = parent


def _load_dependency(repo_root, slug, module_name):
    rel = os.path.join("gen", slug)
    base = None
    if repo_root is not None and os.path.isdir(os.path.join(repo_root, rel)):
        base = os.path.join(repo_root, rel)
    else:
        base = os.path.join(_tool_root(), rel)
    package_init = os.path.join(base, module_name, "__init__.py")
    if os.path.isfile(package_init):
        spec = importlib.util.spec_from_file_location(
            module_name,
            package_init,
            submodule_search_locations=[os.path.dirname(package_init)],
        )
    else:
        spec = importlib.util.spec_from_file_location(
            module_name, os.path.join(base, module_name + ".py")
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# minimal YAML subset


def _strip_comment(line):
    quote = None
    for idx, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (idx == 0 or line[idx - 1] in " \t"):
            return line[:idx]
    return line


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _split_key(content):
    if content[:1] in ("'", '"'):
        end = content.find(content[0], 1)
        if end < 0:
            return None
        after = content[end + 1:]
        if after == ":" or after.startswith(": "):
            return _scalar(content[: end + 1]), after[1:].strip()
        return None
    if content.endswith(":"):
        return content[:-1].strip(), ""
    pos = content.find(": ")
    if pos < 0:
        return None
    return content[:pos].strip(), content[pos + 2:].strip()


def _scalar(text):
    text = text.strip()
    if text.startswith('"'):
        return json.loads(text)
    if text.startswith("'"):
        if len(text) < 2 or not text.endswith("'"):
            raise ValueError("unterminated quoted string: %s" % text)
        return text[1:-1].replace("''", "'")
    if text in ("null", "Null", "NULL", "~"):
        return None
    if text == "[]":
        return []
    if text == "{}":
        return {}
    return text


def _parse_node(lines, i, indent):
    content = lines[i][1]
    if _is_seq_item(content):
        return _parse_seq(lines, i, indent)
    if _split_key(content) is not None:
        return _parse_map(lines, i, indent)
    return _scalar(content), i + 1


def _parse_seq(lines, i, indent):
    out = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip(" ")
        if not rest:
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                value, i = _parse_node(lines, i, lines[i][0])
            else:
                value = None
        else:
            new_indent = indent + (len(content) - len(rest))
            lines[i] = [new_indent, rest]
            value, i = _parse_node(lines, i, new_indent)
        out.append(value)
    return out, i


def _parse_map(lines, i, indent):
    out = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        pair = _split_key(lines[i][1])
        if pair is None:
            raise ValueError("expected a 'key: value' line: %s" % lines[i][1])
        key, rest = pair
        i += 1
        if rest:
            out[key] = _scalar(rest)
        elif i < len(lines) and lines[i][0] > indent:
            out[key], i = _parse_node(lines, i, lines[i][0])
        elif i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
            out[key], i = _parse_seq(lines, i, indent)
        else:
            out[key] = None
    return out, i


def _parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        line = _strip_comment(raw).rstrip()
        stripped = line.strip()
        if not stripped or stripped in ("---", "..."):
            continue
        lines.append([len(line) - len(line.lstrip(" ")), stripped])
    if not lines:
        return None
    value, i = _parse_node(lines, 0, lines[0][0])
    if i != len(lines):
        raise ValueError("unexpected content: %s" % lines[i][1])
    return value


def _yaml_value(value):
    if value is None:
        return "null"
    return json.dumps(str(value))


# ---------------------------------------------------------------------------
# public API


def read_packages(project):
    path = os.path.join(_get(project, "project_dir"), PACKAGES_FILE)
    if not os.path.isfile(path):
        return []
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    try:
        data = _parse_yaml(text)
    except ValueError as exc:
        raise _err("%s: invalid YAML: %s" % (path, exc))
    if not isinstance(data, dict) or not isinstance(data.get("packages"), list):
        raise _err("%s: top level must be a mapping with a 'packages' list" % path)
    specs = []
    for idx, entry in enumerate(data["packages"]):
        if not isinstance(entry, dict) or (("local" in entry) == ("git" in entry)):
            raise _err(
                "%s: packages[%d]: entry must have exactly one of 'local' or 'git'"
                % (path, idx)
            )
        unknown = sorted(set(entry) - _ENTRY_KEYS)
        if unknown:
            raise _err(
                "%s: packages[%d]: unknown key(s): %s" % (path, idx, ", ".join(unknown))
            )
        if "git" in entry:
            if entry.get("revision") is None:
                raise _err("%s: packages[%d]: git package lacks 'revision'" % (path, idx))
            specs.append(
                PackageSpec(
                    kind="git",
                    location=entry["git"],
                    revision=entry["revision"],
                    subdirectory=entry.get("subdirectory"),
                )
            )
        else:
            specs.append(PackageSpec(kind="local", location=entry["local"]))
    return specs


def _identity(spec, base):
    if spec.kind == "local":
        return ("local", os.path.abspath(os.path.join(base, spec.location)))
    return ("git", spec.location, spec.subdirectory)


def _git(args, location, cwd=None):
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(
        ["git"] + args,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT,
        env=env,
    )
    if result.returncode != 0:
        raise _err(
            "git %s failed for %s: %s" % (args[0], location, result.stderr.strip())
        )
    return result.stdout


def _ignore_dirs(names):
    def ignore(dirpath, entries):
        return [
            entry
            for entry in entries
            if entry in names and os.path.isdir(os.path.join(dirpath, entry))
        ]

    return ignore


def _read_lock(project_dir, sha, upgrade):
    lock_path = os.path.join(project_dir, LOCK_FILE)
    if upgrade or not os.path.isfile(lock_path):
        return {}
    with open(lock_path, "r", encoding="utf-8") as handle:
        data = _parse_yaml(handle.read())
    if not isinstance(data, dict) or data.get("packages_sha256") != sha:
        return {}
    return {
        ("git", entry.get("git"), entry.get("subdirectory")): entry.get("commit")
        for entry in (data.get("packages") or [])
        if isinstance(entry, dict)
    }


def _write_lock(project_dir, sha, entries):
    lines = ["packages_sha256: %s" % _yaml_value(sha)]
    if not entries:
        lines.append("packages: []")
    else:
        lines.append("packages:")
        for spec, commit in entries:
            lines.append("  - git: %s" % _yaml_value(spec.location))
            lines.append("    revision: %s" % _yaml_value(spec.revision))
            lines.append("    subdirectory: %s" % _yaml_value(spec.subdirectory))
            lines.append("    commit: %s" % _yaml_value(commit))
    with open(os.path.join(project_dir, LOCK_FILE), "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def install(project, *, upgrade=False, repo_root=None):
    project_config = _load_dependency(repo_root, "project-config", "project_config")
    project_dir = os.path.abspath(_get(project, "project_dir"))
    root_name = _get(project, "name")
    install_path = os.path.join(project_dir, _get(project, "packages_install_path"))
    packages_path = os.path.join(project_dir, PACKAGES_FILE)
    raw = b""
    if os.path.isfile(packages_path):
        with open(packages_path, "rb") as handle:
            raw = handle.read()
    sha = hashlib.sha256(raw).hexdigest()
    root_specs = read_packages(project)
    locked = _read_lock(project_dir, sha, upgrade)

    parent = os.path.dirname(install_path)
    os.makedirs(parent, exist_ok=True)
    staging = tempfile.mkdtemp(prefix=".dmt-packages-", dir=parent)

    installed = []
    seen = set()
    names = {}
    commits = {}

    def place(src, display, spec, commit, ignore_names):
        if not os.path.isfile(os.path.join(src, PROJECT_FILE)):
            raise _err("%s: package has no %s" % (display, PROJECT_FILE))
        pkg_project = project_config.load_project(src)
        name = _get(pkg_project, "name")
        if name == root_name:
            raise _err(
                "package %r at %s is named like the root project at %s"
                % (name, display, project_dir)
            )
        if name in names:
            raise _err(
                "package name %r is provided by both %s and %s"
                % (name, names[name], display)
            )
        names[name] = display
        dest = os.path.join(staging, name)
        shutil.copytree(src, dest, ignore=_ignore_dirs(ignore_names))
        installed.append(
            InstalledPackage(
                name=name,
                kind=spec.kind,
                location=spec.location,
                revision=spec.revision,
                commit=commit,
                path=os.path.join(install_path, name),
            )
        )
        dep_base = src if spec.kind == "local" else dest
        return [(dep, dep_base) for dep in read_packages(pkg_project)]

    try:
        queue = deque((spec, project_dir) for spec in root_specs)
        while queue:
            spec, base = queue.popleft()
            identity = _identity(spec, base)
            if identity in seen:
                continue
            seen.add(identity)
            if spec.kind == "local":
                deps = place(
                    identity[1], identity[1], spec, None,
                    {".git", "target", "dmt_packages"},
                )
            else:
                display = spec.location
                if spec.subdirectory:
                    display = "%s (subdirectory %s)" % (spec.location, spec.subdirectory)
                with tempfile.TemporaryDirectory() as work:
                    clone = os.path.join(work, "repo")
                    _git(["clone", "--quiet", spec.location, clone], spec.location)
                    ref = locked.get(identity) or spec.revision
                    _git(["checkout", "--quiet", str(ref)], spec.location, cwd=clone)
                    commit = _git(["rev-parse", "HEAD"], spec.location, cwd=clone).strip()
                    commits[identity] = commit
                    src = os.path.join(clone, spec.subdirectory) if spec.subdirectory else clone
                    deps = place(src, display, spec, commit, {".git"})
            queue.extend(deps)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    backup = staging + ".old"
    had_previous = os.path.exists(install_path)
    if had_previous:
        os.rename(install_path, backup)
    os.rename(staging, install_path)
    if had_previous:
        shutil.rmtree(backup, ignore_errors=True)

    lock_entries = [
        (spec, commits[_identity(spec, project_dir)])
        for spec in root_specs
        if spec.kind == "git"
    ]
    _write_lock(project_dir, sha, lock_entries)
    return installed


def clean(project):
    install_path = os.path.join(
        _get(project, "project_dir"), _get(project, "packages_install_path")
    )
    if os.path.isdir(install_path):
        shutil.rmtree(install_path)
