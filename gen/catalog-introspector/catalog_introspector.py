"""Catalog Introspector: reads the actual state of a target into a catalog Manifest."""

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


def _module_file(directory, module_name):
    flat = os.path.join(directory, module_name + ".py")
    if os.path.isfile(flat):
        return flat
    return os.path.join(directory, module_name, "__init__.py")


def _load_dependency(slug, module_name, repo_root):
    rel = os.path.join("gen", slug)
    directory = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, rel)
        if os.path.isdir(candidate):
            directory = candidate
    if directory is None:
        directory = os.path.join(_tool_root() or "", rel)
    path = os.path.realpath(_module_file(directory, module_name))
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
    return _load_dependency("manifest-types", "manifest_types", repo_root)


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
        lowered = name.lower()
        if lowered not in seen:
            seen.add(lowered)
            result.append(name)
    return sorted(result, key=lambda n: (n.lower(), n))


def introspect(connection, dialect, schemas, *, database=None, repo_root=None):
    queries = dialect.introspection_queries(schemas, database)
    rows = {name: connection.query(sql) for name, sql in queries.items()}
    catalog = dialect.build_catalog(rows)
    _set(catalog, "metadata", _manifest_types(repo_root).new_metadata())
    return catalog


def write_catalog(catalog, target_dir, *, repo_root=None):
    _manifest_types(repo_root).write_manifest(
        catalog, os.path.join(target_dir, "catalog.json")
    )
