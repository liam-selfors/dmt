"""Catalog introspector: reads the actual state of a target into a catalog."""

import importlib.util
import os
import sys


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key)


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


def _module_file(base_dir, module_name):
    flat = os.path.join(base_dir, module_name + ".py")
    if os.path.isfile(flat):
        return flat
    return os.path.join(base_dir, module_name, "__init__.py")


def _load(module_name, slug, repo_root):
    base_dir = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base_dir = candidate
    if base_dir is None:
        base_dir = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(_module_file(base_dir, module_name))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types(repo_root):
    return _load("manifest_types", "manifest-types", repo_root)


def schemas_for(manifest, *, extra=None):
    nodes = _get(manifest, "nodes")
    names = []
    for unique_id in sorted(nodes):
        node = nodes[unique_id]
        if _get(node, "resource_type") == "entity":
            names.append(_get(node, "schema"))
    if extra is not None:
        names.extend(extra)
    seen = set()
    result = []
    for name in names:
        key = name.lower()
        if key in seen:
            continue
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
