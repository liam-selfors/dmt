"""dmt CLI: routes `dmt <verb>` to the task component implementing that verb."""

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
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return parent
        current = parent


def _load(tool_root, slug):
    module_name = slug.replace("-", "_")
    base = os.path.join(tool_root, "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    if os.path.isfile(flat):
        spec = importlib.util.spec_from_file_location(module_name, flat)
    else:
        pkg_dir = os.path.join(base, module_name)
        spec = importlib.util.spec_from_file_location(
            module_name,
            os.path.join(pkg_dir, "__init__.py"),
            submodule_search_locations=[pkg_dir],
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _print_help():
    print(USAGE)
    for verb, _slug, description in _VERBS:
        print("  " + verb.ljust(12) + " " + description)


def main(argv, *, tool_root=None):
    if tool_root is None:
        tool_root = _default_tool_root()
    if not argv or argv[0] == "help":
        _print_help()
        return 0
    first = argv[0]
    if first in ("--version", "-V"):
        print("dmt " + VERSION)
        return 0
    slug = None
    for verb, verb_slug, _description in _VERBS:
        if verb == first:
            slug = verb_slug
            break
    if slug is None:
        print("dmt: unknown verb " + first, file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 3
    try:
        module = _load(tool_root, slug)
    except Exception as exc:
        print("dmt: cannot load " + slug + ": " + str(exc), file=sys.stderr)
        return 3
    return int(module.main(argv, repo_root=tool_root) or 0)
