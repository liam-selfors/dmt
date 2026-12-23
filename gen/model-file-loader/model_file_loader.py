"""Model File Loader: discovers, renders and parses model files with line positions."""

import importlib.util
import os
import sys
from dataclasses import dataclass, field

import yaml


_SCALAR_TAGS = (
    "tag:yaml.org,2002:int",
    "tag:yaml.org,2002:float",
    "tag:yaml.org,2002:bool",
)


class LoadError(Exception):
    def __init__(self, path, line, message):
        self.path = path
        self.line = line
        self.message = message
        super().__init__(str(self))

    def __str__(self):
        if self.line is None:
            return "%s: %s" % (self.path, self.message)
        return "%s:%d: %s" % (self.path, self.line, self.message)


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
    scalar_texts: dict = field(default_factory=dict)


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_dep(slug, modname, repo_root):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, modname, "__init__.py")
    if os.path.isfile(pkg_init):
        file_path = pkg_init
        search = [os.path.dirname(pkg_init)]
    else:
        file_path = os.path.join(base, modname + ".py")
        search = None
    existing = sys.modules.get(modname)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(file_path):
            return existing
    spec = importlib.util.spec_from_file_location(
        modname, file_path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _project_config(repo_root):
    return _load_dep("project-config", "project_config", repo_root)


def _package_files(package, root, model_paths):
    refs = []
    for model_path in model_paths:
        mp_dir = os.path.join(root, model_path)
        for dirpath, dirnames, filenames in os.walk(mp_dir):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for fname in filenames:
                if fname.startswith("."):
                    continue
                if not (fname.endswith(".yml") or fname.endswith(".yaml")):
                    continue
                full = os.path.join(dirpath, fname)
                rel_path = os.path.relpath(full, root).replace(os.sep, "/")
                rel_dir = os.path.relpath(dirpath, mp_dir).replace(os.sep, "/")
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
    pc = _project_config(repo_root)
    project_dir = os.path.abspath(_get(project, "project_dir"))
    root_name = _get(project, "name")
    result = _package_files(root_name, project_dir, list(_get(project, "model_paths")))

    seen = {root_name: project_dir}
    packages = []
    install_dir = os.path.join(project_dir, _get(project, "packages_install_path"))
    if os.path.isdir(install_dir):
        for entry in sorted(os.listdir(install_dir)):
            pkg_dir = os.path.join(install_dir, entry)
            if not os.path.isfile(os.path.join(pkg_dir, "dmt_project.yml")):
                continue
            cfg = pc.load_project(pkg_dir)
            name = _get(cfg, "name")
            if name in seen:
                raise LoadError(
                    pkg_dir,
                    None,
                    "duplicate package name %s: %s and %s" % (name, seen[name], pkg_dir),
                )
            seen[name] = pkg_dir
            packages.append((name, pkg_dir, list(_get(cfg, "model_paths"))))

    packages.sort(key=lambda p: p[0])
    for name, pkg_dir, model_paths in packages:
        result.extend(_package_files(name, pkg_dir, model_paths))
    return result


def _escape(segment):
    return segment.replace("~", "~0").replace("/", "~1")


def _parse(text, path):
    loader = yaml.SafeLoader(text)
    try:
        try:
            node = loader.get_single_node()
            if node is None:
                return None, {}, {}
            data = loader.construct_document(node)
        except yaml.MarkedYAMLError as e:
            raise LoadError(path, e.problem_mark.line + 1, e.problem)

        positions = {}
        scalar_texts = {}

        def walk(n, pointer):
            positions[pointer] = n.start_mark.line + 1
            if isinstance(n, yaml.MappingNode):
                keys = set()
                for key_node, value_node in n.value:
                    key = loader.construct_object(key_node, deep=True)
                    if key in keys:
                        raise LoadError(
                            path, key_node.start_mark.line + 1, "duplicate key %s" % (key,)
                        )
                    keys.add(key)
                    walk(value_node, pointer + "/" + _escape(str(key)))
            elif isinstance(n, yaml.SequenceNode):
                for i, item in enumerate(n.value):
                    walk(item, pointer + "/" + str(i))
            elif n.style is None and n.tag in _SCALAR_TAGS:
                scalar_texts[pointer] = n.value

        walk(node, "")
        return data, positions, scalar_texts
    finally:
        loader.dispose()


def load_file(ref, project, *, target=None, repo_root=None):
    pc = _project_config(repo_root)
    with open(ref.path, "r", encoding="utf-8") as fh:
        text = fh.read()
    try:
        rendered = pc.render_text(text, project=project, target=target, source_name=ref.path)
    except pc.ConfigError as e:
        raise LoadError(ref.path, None, _get(e, "message"))
    data, positions, scalar_texts = _parse(rendered, ref.path)
    return RawDocument(ref=ref, data=data, positions=positions, scalar_texts=scalar_texts)


def load_all(project, *, target=None, repo_root=None):
    return [
        load_file(ref, project, target=target, repo_root=repo_root)
        for ref in discover(project, repo_root=repo_root)
    ]


def line_of(doc, pointer):
    positions = doc.positions
    line = positions.get(pointer)
    while line is None and pointer:
        pointer = pointer.rpartition("/")[0]
        line = positions.get(pointer)
    return line
