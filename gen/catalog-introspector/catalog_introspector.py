"""Catalog introspector: reads the actual state of a target into a catalog."""

import importlib.util
import os
import sys


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _module_file(base):
    flat = os.path.join(base, "manifest_types.py")
    if os.path.isfile(flat):
        return flat
    return os.path.join(base, "manifest_types", "__init__.py")


def _manifest_types(repo_root):
    name = "manifest_types"
    rel = os.path.join("gen", "manifest-types")
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, rel)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root() or "", rel)
    path = _module_file(base)
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    if path.endswith("__init__.py"):
        spec = importlib.util.spec_from_file_location(
            name, path, submodule_search_locations=[os.path.dirname(path)])
    else:
        spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def schemas_for(manifest, *, extra=None):
    nodes = _get(manifest, "nodes")
    names = []
    for unique_id in sorted(nodes):
        node = nodes[unique_id]
        if _get(node, "resource_type") == "entity":
            names.append(_get(node, "schema"))
    names.extend(extra or [])
    seen = set()
    result = []
    for name in names:
        key = name.lower()
        if key not in seen:
            seen.add(key)
            result.append(name)
    return sorted(result, key=lambda n: (n.lower(), n))


def introspect(connection, dialect, schemas, *, database=None, repo_root=None):
    mt = _manifest_types(repo_root)
    queries = dialect.introspection_queries(schemas, database)
    rows = {}
    for name, sql in queries.items():
        rows[name] = connection.query(sql)
    catalog = dialect.build_catalog(rows)
    _set(catalog, "metadata", mt.new_metadata())
    return catalog


def write_catalog(catalog, target_dir, *, repo_root=None):
    mt = _manifest_types(repo_root)
    mt.write_manifest(catalog, os.path.join(target_dir, "catalog.json"))
