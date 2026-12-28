"""Catalog introspector: reads the actual state of a target into a catalog Manifest."""

import importlib.util
import os
import sys


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    current = here
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _dep_dir(slug, repo_root):
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            return candidate
    root = _tool_root()
    if root is None:
        return os.path.join("gen", slug)
    return os.path.join(root, "gen", slug)


def _load(slug, module_name, repo_root):
    base = _dep_dir(slug, repo_root)
    flat = os.path.join(base, module_name + ".py")
    if os.path.isfile(flat):
        path = flat
        search = None
    else:
        path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(path)]
    resolved = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == resolved:
            return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _manifest_types(repo_root):
    return _load("manifest-types", "manifest_types", repo_root)


def schemas_for(manifest, *, extra=None):
    nodes = _get(manifest, "nodes")
    candidates = []
    for unique_id in sorted(nodes):
        node = nodes[unique_id]
        if _get(node, "resource_type") == "entity":
            candidates.append(_get(node, "schema"))
    if extra is not None:
        candidates.extend(extra)
    seen = set()
    result = []
    for name in candidates:
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(name)
    return sorted(result, key=lambda n: (n.lower(), n))


def introspect(connection, dialect, schemas, *, database=None, repo_root=None):
    mt = _manifest_types(repo_root)
    if not schemas:
        return mt.Manifest(metadata=mt.new_metadata(), project_name=None, nodes={})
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
