"""Model file loader: discovers, renders and parses a project's model files."""

import dataclasses
import importlib.util
import os
import sys

import yaml
from yaml.constructor import SafeConstructor

_MERGE_TAG = "tag:yaml.org,2002:merge"


class LoadError(Exception):
    def __init__(self, path, line, message):
        self.path = path
        self.line = line
        self.message = message
        super().__init__(self.__str__())

    def __str__(self):
        if self.line is None:
            return f"{self.path}: {self.message}"
        return f"{self.path}:{self.line}: {self.message}"


@dataclasses.dataclass(frozen=True)
class ModelFileRef:
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclasses.dataclass
class RawDocument:
    ref: ModelFileRef
    data: object
    positions: dict


# --------------------------------------------------------------------------
# dependency loading


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_dep(repo_root, slug, module_name):
    base = os.path.join(repo_root or "", "gen", slug)
    if not (repo_root and os.path.isdir(base)):
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    if os.path.isfile(flat):
        file_path = flat
        search = None
    else:
        file_path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(file_path)]
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(file_path):
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, file_path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _project_config(repo_root):
    return _load_dep(repo_root, "project-config", "project_config")


# --------------------------------------------------------------------------
# discovery


def _package_files(package, root, model_paths):
    refs = []
    for model_path in model_paths:
        base = os.path.join(root, model_path)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            rel = os.path.relpath(dirpath, base).replace(os.sep, "/")
            rel_dir = "" if rel == "." else rel
            for fn in filenames:
                if fn.startswith(".") or not fn.endswith((".yml", ".yaml")):
                    continue
                full = os.path.join(dirpath, fn)
                refs.append(
                    ModelFileRef(
                        package=package,
                        path=full,
                        rel_path=os.path.relpath(full, root).replace(os.sep, "/"),
                        model_path=model_path,
                        rel_dir=rel_dir,
                    )
                )
    refs.sort(key=lambda r: r.rel_path)
    return refs


def discover(project, *, repo_root=None):
    root_name = _get(project, "name")
    project_dir = os.path.abspath(_get(project, "project_dir"))
    refs = _package_files(root_name, project_dir, _get(project, "model_paths"))

    seen = {root_name: project_dir}
    packages = []
    install_dir = os.path.join(project_dir, _get(project, "packages_install_path"))
    entries = sorted(os.listdir(install_dir)) if os.path.isdir(install_dir) else []
    for entry in entries:
        pkg_dir = os.path.abspath(os.path.join(install_dir, entry))
        if not os.path.isfile(os.path.join(pkg_dir, "dmt_project.yml")):
            continue
        pkg = _project_config(repo_root).load_project(pkg_dir)
        name = _get(pkg, "name")
        if name in seen:
            raise LoadError(
                pkg_dir,
                None,
                f"duplicate package name {name}: {seen[name]} and {pkg_dir}",
            )
        seen[name] = pkg_dir
        packages.append((name, pkg_dir, _get(pkg, "model_paths")))

    for name, pkg_dir, model_paths in sorted(packages, key=lambda p: p[0]):
        refs.extend(_package_files(name, pkg_dir, model_paths))
    return refs


# --------------------------------------------------------------------------
# parsing


def _escape(segment):
    return segment.replace("~", "~0").replace("/", "~1")


def _walk(node, pointer, positions, constructor, path):
    positions[pointer] = node.start_mark.line + 1
    if isinstance(node, yaml.MappingNode):
        seen = []
        for key_node, value_node in node.value:
            if key_node.tag == _MERGE_TAG:
                continue
            key = constructor.construct_object(key_node, deep=True)
            if key in seen:
                raise LoadError(path, key_node.start_mark.line + 1, f"duplicate key {key}")
            seen.append(key)
            _walk(value_node, pointer + "/" + _escape(str(key)), positions, constructor, path)
    elif isinstance(node, yaml.SequenceNode):
        for index, item in enumerate(node.value):
            _walk(item, f"{pointer}/{index}", positions, constructor, path)


def _parse(text, path):
    positions = {}
    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
        if node is None:
            return None, positions
        constructor = SafeConstructor()
        _walk(node, "", positions, constructor, path)
        data = constructor.construct_document(node)
    except yaml.MarkedYAMLError as exc:
        raise LoadError(path, exc.problem_mark.line + 1, exc.problem) from exc
    return data, positions


def load_file(ref, project, *, target=None, repo_root=None):
    pc = _project_config(repo_root)
    with open(ref.path, encoding="utf-8") as fh:
        text = fh.read()
    try:
        rendered = pc.render_text(text, project=project, target=target, source_name=ref.path)
    except pc.ConfigError as exc:
        raise LoadError(ref.path, None, _get(exc, "message")) from exc
    data, positions = _parse(rendered, ref.path)
    return RawDocument(ref=ref, data=data, positions=positions)


def load_all(project, *, target=None, repo_root=None):
    return [
        load_file(ref, project, target=target, repo_root=repo_root)
        for ref in discover(project, repo_root=repo_root)
    ]


def line_of(doc, pointer):
    positions = doc.positions
    while pointer not in positions:
        if pointer == "":
            return None
        pointer = pointer[: pointer.rfind("/")] if "/" in pointer else ""
    return positions[pointer]
