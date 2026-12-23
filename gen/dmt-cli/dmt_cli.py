"""dmt CLI: routes `dmt <verb>` to the task component implementing that verb."""

import functools
import importlib.metadata
import importlib.util
import os
import sys
import tomllib

_VERBS = [
    ("init", "dmt-init", "Create a new dmt project"),
    ("debug", "deploy-task", "Check configuration and connection"),
    ("deps", "compile-task", "Install packages"),
    ("parse", "compile-task", "Validate model files"),
    ("compile", "compile-task", "Compile the project to target/manifest.json"),
    ("ls", "compile-task", "List selected nodes"),
    ("lint", "compile-task", "Check modelling standards"),
    ("plan", "deploy-task", "Plan the migration for a target"),
    ("apply", "deploy-task", "Apply the migration to a target"),
    ("test", "deploy-task", "Run integrity tests"),
    ("unlock", "deploy-task", "Release a stale deploy lock"),
    ("import", "interop-task", "Import a warehouse schema or DDL as model files"),
    ("dbt", "interop-task", "Export dbt sources and contracts, show dbt lineage"),
    ("export", "export-task", "Export a FastAPI app that serves the model"),
    ("docs", "docs-task", "Generate or serve the documentation site"),
    ("erd", "docs-task", "Export the ERD to diagram formats"),
    ("conformance", "conformance-task", "Verify dmt against a live target"),
    ("clean", "compile-task", "Remove target/ and installed packages"),
    ("schema", "compile-task", "Print the model file JSON Schema"),
]

_USAGE = "usage: dmt <verb> [args]"


def verbs():
    return list(_VERBS)


def _gen_parent():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


@functools.lru_cache(maxsize=None)
def _version():
    root = _gen_parent()
    if root is not None:
        path = os.path.join(root, "pyproject.toml")
        if os.path.isfile(path):
            with open(path, "rb") as fh:
                project = tomllib.load(fh).get("project", {})
            if project.get("name") == "biform-dmt":
                return str(project["version"])
    try:
        return importlib.metadata.version("biform-dmt")
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


def _print_usage():
    print(_USAGE)
    for verb, _slug, desc in _VERBS:
        print("  " + verb.ljust(12) + " " + desc)


def _load(slug, tool_root):
    name = slug.replace("-", "_")
    base = os.path.join(tool_root, "gen", slug)
    flat = os.path.join(base, name + ".py")
    pkg_dir = os.path.join(base, name)
    pkg_init = os.path.join(pkg_dir, "__init__.py")
    if os.path.isfile(flat):
        path, locations = flat, None
    elif os.path.isfile(pkg_init):
        path, locations = pkg_init, [pkg_dir]
    else:
        raise ImportError("no module %s in %s" % (name, base))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main(argv, *, tool_root=None):
    argv = list(argv)
    if tool_root is None:
        tool_root = _gen_parent()
    if not argv or argv[0] in ("help", "--help", "-h"):
        _print_usage()
        return 0
    if argv[0] in ("--version", "-V"):
        print("dmt " + _version())
        return 0
    slug = None
    for verb, comp, _desc in _VERBS:
        if verb == argv[0]:
            slug = comp
            break
    if slug is None:
        print("dmt: unknown verb " + argv[0], file=sys.stderr)
        print(_USAGE, file=sys.stderr)
        return 3
    try:
        module = _load(slug, tool_root)
    except Exception as exc:
        print("dmt: cannot load %s: %s" % (slug, exc), file=sys.stderr)
        return 3
    return int(module.main(argv, repo_root=tool_root) or 0)
