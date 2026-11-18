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


def _load(repo_root, slug, module_name):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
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


def _manifest_types(repo_root):
    return _load(repo_root, "manifest-types", "manifest_types")


def schemas_for(manifest, *, extra=None):
    nodes = _get(manifest, "nodes")
    names = []
    for uid in sorted(nodes):
        node = nodes[uid]
        if _get(node, "resource_type") == "entity":
            names.append(_get(node, "schema"))
    if extra is not None:
        names.extend(extra)
    seen = {}
    for name in names:
        key = name.lower()
        if key not in seen:
            seen[key] = name
    return sorted(seen.values(), key=lambda n: (n.lower(), n))


def introspect(connection, dialect, schemas, *, database=None, repo_root=None):
    queries = dialect.introspection_queries(schemas, database)
    rows = {}
    for name, sql in queries.items():
        rows[name] = connection.query(sql)
    catalog = dialect.build_catalog(rows)
    mt = _manifest_types(repo_root)
    _set(catalog, "metadata", mt.new_metadata())
    return catalog


def write_catalog(catalog, target_dir, *, repo_root=None):
    mt = _manifest_types(repo_root)
    mt.write_manifest(catalog, os.path.join(target_dir, "catalog.json"))
