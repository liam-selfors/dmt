"""Catalog Introspector: reads the actual state of a target into a catalog."""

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


def _dep_file(base, slug, module_name):
    directory = os.path.join(base, "gen", slug)
    if not os.path.isdir(directory):
        return None
    flat = os.path.join(directory, module_name + ".py")
    if os.path.isfile(flat):
        return flat
    return os.path.join(directory, module_name, "__init__.py")


def _load_dep(slug, module_name, repo_root):
    path = None
    if repo_root is not None:
        path = _dep_file(repo_root, slug, module_name)
    if path is None:
        path = _dep_file(_tool_root(), slug, module_name)
    path = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    if os.path.basename(path) == "__init__.py":
        spec = importlib.util.spec_from_file_location(
            module_name, path, submodule_search_locations=[os.path.dirname(path)]
        )
    else:
        spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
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
        folded = name.lower()
        if folded not in seen:
            seen.add(folded)
            result.append(name)
    return sorted(result, key=lambda n: (n.lower(), n))


def introspect(connection, dialect, schemas, *, database=None, repo_root=None):
    manifest_types = _load_dep("manifest-types", "manifest_types", repo_root)
    queries = dialect.introspection_queries(schemas, database)
    rows = {name: connection.query(sql) for name, sql in queries.items()}
    catalog = dialect.build_catalog(rows)
    _set(catalog, "metadata", manifest_types.new_metadata())
    return catalog


def write_catalog(catalog, target_dir, *, repo_root=None):
    manifest_types = _load_dep("manifest-types", "manifest_types", repo_root)
    manifest_types.write_manifest(catalog, os.path.join(target_dir, "catalog.json"))
