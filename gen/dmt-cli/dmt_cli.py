"""dmt CLI: routes `dmt <verb>` to the task component implementing that verb."""

import importlib.util
import os
import sys

VERSION = "0.1.0a7"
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
    ("export", "export-task", "Export a FastAPI app that serves the model"),
    ("docs", "docs-task", "Generate or serve the documentation site"),
    ("erd", "docs-task", "Export the ERD to diagram formats"),
    ("conformance", "conformance-task", "Verify dmt against a live target"),
    ("clean", "compile-task", "Remove target/ and installed packages"),
    ("schema", "compile-task", "Print the model file JSON Schema"),
]


def verbs():
    """Return (verb, component slug, description) tuples in Verbs.md order."""
    return list(_VERBS)


def _default_tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            raise RuntimeError("no gen directory above " + __file__)
        here = parent


def _load(slug, tool_root):
    module_name = slug.replace("-", "_")
    base = os.path.join(tool_root, "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    pkg = os.path.join(base, module_name, "__init__.py")
    if os.path.isfile(flat):
        path, search = flat, None
    elif os.path.isfile(pkg):
        path, search = pkg, [os.path.dirname(pkg)]
    else:
        raise ImportError("no module %s in %s" % (module_name, base))

    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing

    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _print_help():
    print(USAGE)
    for verb, _slug, description in _VERBS:
        print("  %s %s" % (verb.ljust(12), description))


def main(argv, *, tool_root=None):
    argv = list(argv)
    if not argv or argv[0] in ("help", "--help", "-h"):
        _print_help()
        return 0
    first = argv[0]
    if first in ("--version", "-V"):
        print("dmt " + VERSION)
        return 0
    table = {verb: slug for verb, slug, _d in _VERBS}
    if first not in table:
        print("dmt: unknown verb %s" % first, file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 3
    if tool_root is None:
        tool_root = _default_tool_root()
    slug = table[first]
    try:
        module = _load(slug, tool_root)
    except Exception as exc:
        print("dmt: cannot load %s: %s" % (slug, exc.args[0] if isinstance(exc, ImportError) and exc.args else exc), file=sys.stderr)
        return 3
    return int(module.main(argv, repo_root=tool_root) or 0)
