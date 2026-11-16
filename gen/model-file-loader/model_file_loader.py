"""Model File Loader: discovers, renders and parses dmt model files."""

import importlib.util
import os
import sys
from dataclasses import dataclass

import yaml

_DEP_CACHE = {}

_MERGE_TAG = "tag:yaml.org,2002:merge"


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_dep(repo_root, slug, module_name):
    rel = os.path.join("gen", slug)
    base = None
    if repo_root is not None and os.path.isdir(os.path.join(repo_root, rel)):
        base = os.path.join(repo_root, rel)
    else:
        base = os.path.join(_tool_root(), rel)
    base = os.path.abspath(base)
    flat = os.path.join(base, module_name + ".py")
    if os.path.isfile(flat):
        path = flat
        locations = None
    else:
        path = os.path.join(base, module_name, "__init__.py")
        locations = [os.path.dirname(path)]
    if path in _DEP_CACHE:
        return _DEP_CACHE[path]
    load_name = "_dmt_dep_%s_%x" % (module_name, abs(hash(path)))
    spec = importlib.util.spec_from_file_location(
        load_name, path, submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[load_name] = module
    spec.loader.exec_module(module)
    _DEP_CACHE[path] = module
    return module


def _project_config(repo_root):
    return _load_dep(repo_root, "project-config", "project_config")


class LoadError(Exception):
    def __init__(self, path, line, message):
        self.path = path
        self.line = line
        self.message = message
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


def _scan_package(package, pkg_dir, model_paths):
    refs = []
    for model_path in model_paths:
        base = os.path.join(pkg_dir, model_path)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for fname in filenames:
                if fname.startswith("."):
                    continue
                if not (fname.endswith(".yml") or fname.endswith(".yaml")):
                    continue
                full = os.path.join(dirpath, fname)
                rel_path = os.path.relpath(full, pkg_dir).replace(os.sep, "/")
                rel_dir = os.path.relpath(dirpath, base).replace(os.sep, "/")
                if rel_dir == ".":
                    rel_dir = ""
                refs.append(
                    ModelFileRef(
                        package=package,
                        path=full,
                        rel_path=rel_path,
                        model_path=model_path,
                        rel_dir=rel_dir,
                    )
                )
    refs.sort(key=lambda r: r.rel_path)
    return refs


def discover(project, *, repo_root=None):
    root_dir = os.path.abspath(_get(project, "project_dir"))
    root_name = _get(project, "name")
    seen = {root_name: root_dir}
    packages = []
    install_dir = os.path.join(root_dir, _get(project, "packages_install_path"))
    if os.path.isdir(install_dir):
        pc = _project_config(repo_root)
        for entry in sorted(os.listdir(install_dir)):
            pkg_dir = os.path.join(install_dir, entry)
            if not os.path.isfile(os.path.join(pkg_dir, "dmt_project.yml")):
                continue
            pkg = pc.load_project(pkg_dir)
            name = _get(pkg, "name")
            if name in seen:
                raise LoadError(
                    pkg_dir,
                    None,
                    "duplicate package %s: %s and %s" % (name, seen[name], pkg_dir),
                )
            seen[name] = pkg_dir
            packages.append((name, pkg_dir, _get(pkg, "model_paths")))
    packages.sort(key=lambda p: p[0])
    refs = _scan_package(root_name, root_dir, _get(project, "model_paths"))
    for name, pkg_dir, model_paths in packages:
        refs.extend(_scan_package(name, pkg_dir, model_paths))
    return refs


def _escape(segment):
    return segment.replace("~", "~0").replace("/", "~1")


def _walk(loader, node, pointer, positions, path):
    positions[pointer] = node.start_mark.line + 1
    if isinstance(node, yaml.MappingNode):
        seen = set()
        for key_node, value_node in node.value:
            if key_node.tag == _MERGE_TAG:
                continue
            key = loader.construct_object(key_node, deep=True)
            if key in seen:
                raise LoadError(
                    path, key_node.start_mark.line + 1, "duplicate key %s" % (key,)
                )
            seen.add(key)
            _walk(loader, value_node, pointer + "/" + _escape(str(key)), positions, path)
    elif isinstance(node, yaml.SequenceNode):
        for index, item in enumerate(node.value):
            _walk(loader, item, "%s/%d" % (pointer, index), positions, path)


def _parse(text, path):
    loader = yaml.SafeLoader(text)
    positions = {}
    try:
        node = loader.get_single_node()
        if node is None:
            return None, positions
        _walk(loader, node, "", positions, path)
        data = loader.construct_document(node)
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        raise LoadError(path, mark.line + 1, exc.problem)
    finally:
        loader.dispose()
    return data, positions


def load_file(ref, project, *, target=None, repo_root=None):
    pc = _project_config(repo_root)
    with open(ref.path, "r", encoding="utf-8") as fh:
        text = fh.read()
    try:
        rendered = pc.render_text(
            text, project=project, target=target, source_name=ref.path
        )
    except pc.ConfigError as exc:
        raise LoadError(ref.path, None, _get(exc, "message"))
    data, positions = _parse(rendered, ref.path)
    return RawDocument(ref=ref, data=data, positions=positions)


def load_all(project, *, target=None, repo_root=None):
    return [
        load_file(ref, project, target=target, repo_root=repo_root)
        for ref in discover(project, repo_root=repo_root)
    ]


def line_of(doc, pointer):
    positions = doc.positions
    p = pointer
    while p not in positions:
        if not p:
            return None
        p = p.rpartition("/")[0]
    return positions[p]
