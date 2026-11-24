"""Catalog Introspector: reads the actual state of a target into a catalog."""

import importlib.util
import os
import sys


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load(slug, module_name, repo_root):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    package_dir = None
    if not os.path.isfile(path):
        package_dir = os.path.join(base, module_name)
        path = os.path.join(package_dir, "__init__.py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    if package_dir is None:
        spec = importlib.util.spec_from_file_location(module_name, path)
    else:
        spec = importlib.util.spec_from_file_location(
            module_name, path, submodule_search_locations=[package_dir]
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types(repo_root):
    return _load("manifest-types", "manifest_types", repo_root)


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
    metadata = mt.new_metadata()
    if isinstance(catalog, dict):
        catalog["metadata"] = metadata
    else:
        catalog.metadata = metadata
    return catalog


def write_catalog(catalog, target_dir, *, repo_root=None):
    mt = _manifest_types(repo_root)
    mt.write_manifest(catalog, os.path.join(target_dir, "catalog.json"))
