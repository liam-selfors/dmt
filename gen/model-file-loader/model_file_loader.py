"""Model File Loader: discovers, renders and parses model files with line positions."""

import importlib.util
import os
import posixpath
import sys
from dataclasses import dataclass, field

import yaml


_DEP_SLUG = "project-config"
_DEP_MODULE = "project_config"


class LoadError(Exception):
    def __init__(self, path, line, message):
        self.path = path
        self.line = line
        self.message = message
        if line is None:
            text = "%s: %s" % (path, message)
        else:
            text = "%s:%s: %s" % (path, line, message)
        super().__init__(text)


@dataclass(frozen=True)
class ModelFileRef:
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclass
class RawDocument:
    ref: ModelFileRef
    data: object = None
    positions: dict = field(default_factory=dict)


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _load_project_config(repo_root):
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", _DEP_SLUG)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    path = os.path.join(base, _DEP_MODULE + ".py")
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _scan(package, pkg_root, model_paths):
    refs = []
    for model_path in model_paths:
        base = os.path.join(pkg_root, model_path)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                if name.startswith(".") or not name.endswith((".yml", ".yaml")):
                    continue
                full = os.path.join(dirpath, name)
                rel_path = os.path.relpath(full, pkg_root).replace(os.sep, "/")
                rel_file = os.path.relpath(full, base).replace(os.sep, "/")
                refs.append(ModelFileRef(
                    package=package,
                    path=full,
                    rel_path=rel_path,
                    model_path=model_path,
                    rel_dir=posixpath.dirname(rel_file),
                ))
    refs.sort(key=lambda r: r.rel_path)
    return refs


def discover(project, *, repo_root=None):
    pc = _load_project_config(repo_root)
    project_dir = os.path.abspath(_get(project, "project_dir"))
    root_name = _get(project, "name")
    seen = {root_name: project_dir}
    packages = []
    pkgs_dir = os.path.join(project_dir, _get(project, "packages_install_path"))
    entries = sorted(os.listdir(pkgs_dir)) if os.path.isdir(pkgs_dir) else []
    for entry in entries:
        pkg_dir = os.path.join(pkgs_dir, entry)
        if not os.path.isfile(os.path.join(pkg_dir, "dmt_project.yml")):
            continue
        cfg = pc.load_project(pkg_dir)
        name = _get(cfg, "name")
        if name in seen:
            raise LoadError(
                pkg_dir, None,
                "duplicate package name %s: %s and %s" % (name, seen[name], pkg_dir),
            )
        seen[name] = pkg_dir
        packages.append((name, pkg_dir, _get(cfg, "model_paths")))
    refs = _scan(root_name, project_dir, _get(project, "model_paths"))
    for name, pkg_dir, model_paths in sorted(packages, key=lambda p: p[0]):
        refs.extend(_scan(name, pkg_dir, model_paths))
    return refs


def _escape(segment):
    return segment.replace("~", "~0").replace("/", "~1")


def _walk(node, pointer, line, positions, path):
    positions[pointer] = line
    if isinstance(node, yaml.MappingNode):
        seen = set()
        for key_node, value_node in node.value:
            key = str(key_node.value)
            key_line = key_node.start_mark.line + 1
            if key in seen:
                raise LoadError(path, key_line, "duplicate key %s" % key)
            seen.add(key)
            _walk(value_node, pointer + "/" + _escape(key), key_line, positions, path)
    elif isinstance(node, yaml.SequenceNode):
        for index, item in enumerate(node.value):
            _walk(item, "%s/%d" % (pointer, index), item.start_mark.line + 1,
                  positions, path)


def _parse(text, path):
    positions = {}
    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
        if node is None:
            return None, positions
        _walk(node, "", node.start_mark.line + 1, positions, path)
        data = yaml.SafeLoader("").construct_document(node)
    except yaml.MarkedYAMLError as exc:
        raise LoadError(path, exc.problem_mark.line + 1, exc.problem)
    return data, positions


def load_file(ref, project, *, target=None, repo_root=None):
    pc = _load_project_config(repo_root)
    path = ref.path
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    try:
        rendered = pc.render_text(text, project=project, target=target, source_name=path)
    except pc.ConfigError as exc:
        raise LoadError(path, None, _get(exc, "message"))
    data, positions = _parse(rendered, path)
    return RawDocument(ref=ref, data=data, positions=positions)


def load_all(project, *, target=None, repo_root=None):
    return [
        load_file(ref, project, target=target, repo_root=repo_root)
        for ref in discover(project, repo_root=repo_root)
    ]


def line_of(doc, pointer):
    positions = doc.positions
    current = pointer
    while True:
        if current in positions:
            return positions[current]
        if current == "":
            return None
        current = current[:max(current.rfind("/"), 0)]
