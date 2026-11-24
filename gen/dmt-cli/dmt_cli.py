"""dmt CLI: routes `dmt <verb>` to the task component implementing that verb."""

import importlib.util
import os
import sys
from pathlib import Path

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
    for parent in Path(__file__).resolve().parents:
        if parent.name == "gen":
            return str(parent.parent)
    return None


class _LoadError(Exception):
    pass


def _load(tool_root, slug):
    module = slug.replace("-", "_")
    comp_dir = os.path.join(tool_root, "gen", slug)
    flat = os.path.join(comp_dir, module + ".py")
    pkg = os.path.join(comp_dir, module, "__init__.py")
    if os.path.isfile(flat):
        path = flat
        search = None
    elif os.path.isfile(pkg):
        path = pkg
        search = [os.path.dirname(pkg)]
    else:
        raise _LoadError("no module %s in %s/gen/%s" % (module, tool_root, slug))

    existing = sys.modules.get(module)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing

    try:
        spec = importlib.util.spec_from_file_location(
            module, path, submodule_search_locations=search
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules[module] = mod
        spec.loader.exec_module(mod)
    except Exception as exc:
        sys.modules.pop(module, None)
        raise _LoadError(str(exc))
    return mod


def main(argv, *, tool_root=None):
    if tool_root is None:
        tool_root = _default_tool_root()
    argv = list(argv)

    if not argv or argv[0] == "help":
        print(USAGE)
        for verb, _slug, description in _VERBS:
            print("  %-12s %s" % (verb, description))
        return 0

    head = argv[0]
    if head in ("--version", "-V"):
        print("dmt %s" % VERSION)
        return 0

    slug = None
    for verb, verb_slug, _description in _VERBS:
        if verb == head:
            slug = verb_slug
            break
    if slug is None:
        print("dmt: unknown verb %s" % head, file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 3

    try:
        mod = _load(tool_root, slug)
    except _LoadError as exc:
        print("dmt: cannot load %s: %s" % (slug, exc), file=sys.stderr)
        return 3

    return int(mod.main(argv, repo_root=tool_root) or 0)
