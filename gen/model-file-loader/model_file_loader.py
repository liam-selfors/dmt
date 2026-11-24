"""Model File Loader: discovers, renders and parses dmt model files."""

import hashlib
import importlib.util
import os
import sys
from dataclasses import dataclass

import yaml

_DEP_SLUG = "project-config"
_DEP_MODULE = "project_config"
_dep_cache = {}


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _project_config(repo_root):
    dep_dir = None
    if repo_root is not None:
        dep_dir = os.path.join(repo_root, "gen", _DEP_SLUG)
    if dep_dir is None or not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    dep_dir = os.path.abspath(dep_dir)
    if dep_dir in _dep_cache:
        return _dep_cache[dep_dir]
    name = "_mfl_dep_%s_%s" % (
        _DEP_MODULE,
        hashlib.md5(dep_dir.encode("utf-8")).hexdigest(),
    )
    flat = os.path.join(dep_dir, _DEP_MODULE + ".py")
    if os.path.isfile(flat):
        spec = importlib.util.spec_from_file_location(name, flat)
    else:
        pkg_dir = os.path.join(dep_dir, _DEP_MODULE)
        spec = importlib.util.spec_from_file_location(
            name,
            os.path.join(pkg_dir, "__init__.py"),
            submodule_search_locations=[pkg_dir],
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    _dep_cache[dep_dir] = module
    return module


class LoadError(Exception):
    def __init__(self, message, path=None, line=None):
        self.message = message
        self.path = path
        self.line = line
        super().__init__(self.__str__())

    def __str__(self):
        if self.line is None:
            return "%s: %s" % (self.path, self.message)
        return "%s:%s: %s" % (self.path, self.line, self.message)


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
    data: object
    positions: dict


def _package_files(package, root, model_paths):
    refs = []
    for mp in model_paths:
        base = os.path.join(root, mp)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            rel_dir = os.path.relpath(dirpath, base)
            rel_dir = "" if rel_dir == "." else rel_dir.replace(os.sep, "/")
            for fname in filenames:
                if fname.startswith("."):
                    continue
                if not (fname.endswith(".yml") or fname.endswith(".yaml")):
                    continue
                path = os.path.join(dirpath, fname)
                refs.append(
                    ModelFileRef(
                        package=package,
                        path=path,
                        rel_path=os.path.relpath(path, root).replace(os.sep, "/"),
                        model_path=mp,
                        rel_dir=rel_dir,
                    )
                )
    refs.sort(key=lambda r: r.rel_path)
    return refs


def discover(project, *, repo_root=None):
    root_name = _get(project, "name")
    project_dir = _get(project, "project_dir")
    result = _package_files(root_name, project_dir, _get(project, "model_paths"))

    install_dir = os.path.join(project_dir, _get(project, "packages_install_path"))
    seen = {root_name: project_dir}
    packages = []
    if os.path.isdir(install_dir):
        for entry in sorted(os.listdir(install_dir)):
            pkg_dir = os.path.join(install_dir, entry)
            if not os.path.isfile(os.path.join(pkg_dir, "dmt_project.yml")):
                continue
            pkg = _project_config(repo_root).load_project(pkg_dir)
            name = _get(pkg, "name")
            if name in seen:
                raise LoadError(
                    "duplicate package name %s: %s and %s" % (name, seen[name], pkg_dir),
                    path=pkg_dir,
                )
            seen[name] = pkg_dir
            packages.append((name, pkg_dir, _get(pkg, "model_paths")))
    packages.sort(key=lambda p: p[0])
    for name, pkg_dir, model_paths in packages:
        result.extend(_package_files(name, pkg_dir, model_paths))
    return result


def _escape(segment):
    return segment.replace("~", "~0").replace("/", "~1")


def _walk(node, pointer, positions, path):
    positions[pointer] = node.start_mark.line + 1
    if isinstance(node, yaml.MappingNode):
        seen = set()
        for key_node, value_node in node.value:
            text = str(key_node.value)
            ident = (key_node.tag, text)
            if ident in seen:
                raise LoadError(
                    "duplicate key %s" % text,
                    path=path,
                    line=key_node.start_mark.line + 1,
                )
            seen.add(ident)
            _walk(value_node, pointer + "/" + _escape(text), positions, path)
    elif isinstance(node, yaml.SequenceNode):
        for index, item in enumerate(node.value):
            _walk(item, "%s/%d" % (pointer, index), positions, path)


def load_file(ref, project, *, target=None, repo_root=None):
    path = ref.path
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    pc = _project_config(repo_root)
    try:
        rendered = pc.render_text(text, project=project, target=target, source_name=path)
    except pc.ConfigError as exc:
        raise LoadError(_get(exc, "message"), path=path)
    positions = {}
    try:
        node = yaml.compose(rendered, Loader=yaml.SafeLoader)
        if node is None:
            return RawDocument(ref=ref, data=None, positions=positions)
        _walk(node, "", positions, path)
        data = yaml.SafeLoader("").construct_document(node)
    except yaml.MarkedYAMLError as exc:
        raise LoadError(exc.problem, path=path, line=exc.problem_mark.line + 1)
    return RawDocument(ref=ref, data=data, positions=positions)


def load_all(project, *, target=None, repo_root=None):
    return [
        load_file(ref, project, target=target, repo_root=repo_root)
        for ref in discover(project, repo_root=repo_root)
    ]


def line_of(doc, pointer):
    positions = doc.positions
    p = pointer
    while True:
        if p in positions:
            return positions[p]
        if p == "":
            return None
        p = p[: max(p.rfind("/"), 0)]
