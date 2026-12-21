"""dmt CLI: routes `dmt <verb>` to the task component implementing that verb."""

import importlib.util
import os
import sys

VERSION = "0.1.0a4"

USAGE = "usage: dmt <verb> [args]"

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
    ("docs", "docs-task", "Generate or serve the documentation site"),
    ("erd", "docs-task", "Export the ERD to diagram formats"),
    ("conformance", "conformance-task", "Verify dmt against a live target"),
    ("clean", "compile-task", "Remove target/ and installed packages"),
    ("schema", "compile-task", "Print the model file JSON Schema"),
]


class _LoadError(Exception):
    pass


def verbs():
    """Return (verb, component slug, description) tuples in table order."""
    return list(_VERBS)


def _default_tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen":
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return os.path.dirname(path)


def _load_component(tool_root, slug):
    module_name = slug.replace("-", "_")
    base = os.path.join(tool_root, "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    pkg_dir = os.path.join(base, module_name)
    pkg_init = os.path.join(pkg_dir, "__init__.py")
    if os.path.isfile(flat):
        path = flat
        spec_kwargs = {}
    elif os.path.isfile(pkg_init):
        path = pkg_init
        spec_kwargs = {"submodule_search_locations": [pkg_dir]}
    else:
        raise _LoadError("no module %s in %s" % (module_name, base))

    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) or ""
    if existing is not None and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing

    spec = importlib.util.spec_from_file_location(module_name, path, **spec_kwargs)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _print_help():
    print(USAGE)
    for verb, _slug, description in _VERBS:
        print("  %s %s" % (verb.ljust(12), description))


def main(argv, *, tool_root=None):
    if tool_root is None:
        tool_root = _default_tool_root()

    if not argv or argv[0] in ("help", "--help", "-h"):
        _print_help()
        return 0

    first = argv[0]
    if first in ("--version", "-V"):
        print("dmt %s" % VERSION)
        return 0

    for verb, slug, _description in _VERBS:
        if verb == first:
            try:
                module = _load_component(tool_root, slug)
            except Exception as exc:
                print("dmt: cannot load %s: %s" % (slug, exc), file=sys.stderr)
                return 3
            return int(module.main(argv, repo_root=tool_root) or 0)

    print("dmt: unknown verb %s" % first, file=sys.stderr)
    print(USAGE, file=sys.stderr)
    return 3
