"""dmt CLI: routes ``dmt <verb>`` to the task component implementing it."""

import importlib.util
import os
import sys

VERSION = "0.1.0"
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


def verbs():
    """Return (verb, component slug, description) tuples in table order."""
    return list(_VERBS)


def _default_tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_module(name, path, package_dir):
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    if package_dir is None:
        spec = importlib.util.spec_from_file_location(name, path)
    else:
        spec = importlib.util.spec_from_file_location(
            name, path, submodule_search_locations=[package_dir]
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def _print_help():
    print(USAGE)
    for verb, _slug, desc in _VERBS:
        print("  " + verb.ljust(12) + " " + desc)


def main(argv, *, tool_root=None):
    if tool_root is None:
        tool_root = _default_tool_root()
    if not argv or argv[0] in ("help", "--help", "-h"):
        _print_help()
        return 0
    if argv[0] in ("--version", "-V"):
        print("dmt " + VERSION)
        return 0
    table = {verb: slug for verb, slug, _desc in _VERBS}
    slug = table.get(argv[0])
    if slug is None:
        print("dmt: unknown verb " + argv[0], file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 3
    module_name = slug.replace("-", "_")
    comp_dir = os.path.join(tool_root, "gen", slug)
    flat = os.path.join(comp_dir, module_name + ".py")
    pkg_dir = os.path.join(comp_dir, module_name)
    pkg_init = os.path.join(pkg_dir, "__init__.py")
    try:
        if os.path.isfile(flat):
            module = _load_module(module_name, flat, None)
        elif os.path.isfile(pkg_init):
            module = _load_module(module_name, pkg_init, pkg_dir)
        else:
            raise ImportError(
                "no module " + module_name + " in "
                + os.path.join(tool_root, "gen", slug)
            )
    except Exception as exc:
        print("dmt: cannot load " + slug + ": " + str(exc), file=sys.stderr)
        return 3
    return int(module.main(argv, repo_root=tool_root) or 0)
