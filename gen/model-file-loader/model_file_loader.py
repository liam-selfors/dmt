"""Model File Loader: discovers model files, renders them through Jinja and
parses them as YAML while recording the source line of every value."""

import importlib.util
import os
import sys
from dataclasses import dataclass

import yaml


_DEP_SLUG = "project-config"
_DEP_MODULE = "project_config"
_DEP_CACHE = {}


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _project_config(repo_root):
    rel = os.path.join("gen", _DEP_SLUG)
    base = os.path.join(repo_root, rel) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), rel)
    flat = os.path.join(base, _DEP_MODULE + ".py")
    if os.path.isfile(flat):
        path = flat
        search = None
    else:
        path = os.path.join(base, _DEP_MODULE, "__init__.py")
        search = [os.path.dirname(path)]
    mod = _DEP_CACHE.get(path)
    if mod is None:
        spec = importlib.util.spec_from_file_location(
            _DEP_MODULE, path, submodule_search_locations=search
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules[_DEP_MODULE] = mod
        spec.loader.exec_module(mod)
        _DEP_CACHE[path] = mod
    return mod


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


def _package_files(package, pkg_root, model_paths):
    refs = []
    for mp in model_paths:
        base = os.path.join(pkg_root, mp)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            rel_dir = os.path.relpath(dirpath, base).replace(os.sep, "/")
            if rel_dir == ".":
                rel_dir = ""
            for fn in filenames:
                if fn.startswith("."):
                    continue
                if not (fn.endswith(".yml") or fn.endswith(".yaml")):
                    continue
                path = os.path.join(dirpath, fn)
                rel_path = os.path.relpath(path, pkg_root).replace(os.sep, "/")
                refs.append(ModelFileRef(package, path, rel_path, mp, rel_dir))
    refs.sort(key=lambda r: r.rel_path)
    return refs


def discover(project, *, repo_root=None):
    project_dir = _get(project, "project_dir")
    root_name = _get(project, "name")
    result = _package_files(root_name, project_dir, _get(project, "model_paths"))

    seen = {root_name: project_dir}
    packages = []
    pkgs_dir = os.path.join(project_dir, _get(project, "packages_install_path"))
    if os.path.isdir(pkgs_dir):
        pc = None
        for entry in sorted(os.listdir(pkgs_dir)):
            d = os.path.join(pkgs_dir, entry)
            if not os.path.isfile(os.path.join(d, "dmt_project.yml")):
                continue
            if pc is None:
                pc = _project_config(repo_root)
            cfg = pc.load_project(d)
            name = _get(cfg, "name")
            if name in seen:
                raise LoadError(
                    d, None,
                    "duplicate package %s: %s and %s" % (name, seen[name], d),
                )
            seen[name] = d
            packages.append((name, d, _get(cfg, "model_paths")))

    packages.sort(key=lambda p: p[0])
    for name, d, model_paths in packages:
        result.extend(_package_files(name, d, model_paths))
    return result


def _escape(segment):
    return segment.replace("~", "~0").replace("/", "~1")


def _walk(loader, node, pointer, positions, path):
    positions[pointer] = node.start_mark.line + 1
    if isinstance(node, yaml.MappingNode):
        seen = set()
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node, deep=True)
            if key in seen:
                raise LoadError(
                    path, key_node.start_mark.line + 1, "duplicate key %s" % (key,)
                )
            seen.add(key)
            _walk(loader, value_node, pointer + "/" + _escape(str(key)),
                  positions, path)
    elif isinstance(node, yaml.SequenceNode):
        for i, item in enumerate(node.value):
            _walk(loader, item, "%s/%d" % (pointer, i), positions, path)


def _parse(text, path):
    loader = yaml.SafeLoader(text)
    try:
        try:
            node = loader.get_single_node()
        except yaml.MarkedYAMLError as e:
            raise LoadError(path, e.problem_mark.line + 1, e.problem)
        positions = {}
        if node is None:
            return None, positions
        _walk(loader, node, "", positions, path)
        data = loader.construct_document(node)
        return data, positions
    finally:
        loader.dispose()


def load_file(ref, project, *, target=None, repo_root=None):
    pc = _project_config(repo_root)
    with open(ref.path, encoding="utf-8") as f:
        text = f.read()
    try:
        rendered = pc.render_text(
            text, project=project, target=target, source_name=ref.path
        )
    except pc.ConfigError as e:
        raise LoadError(ref.path, None, _get(e, "message"))
    data, positions = _parse(rendered, ref.path)
    return RawDocument(ref, data, positions)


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
        p = p[: p.rfind("/")]
