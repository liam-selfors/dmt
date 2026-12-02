"""Catalog Introspector: reads the actual state of a target into a catalog."""

import importlib.util
import os
import sys


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, modname, repo_root):
    bases = []
    if repo_root is not None:
        bases.append(repo_root)
    tool_root = _tool_root()
    if tool_root is not None:
        bases.append(tool_root)
    dep_dir = None
    for base in bases:
        candidate = os.path.join(base, "gen", slug)
        if os.path.isdir(candidate):
            dep_dir = candidate
            break
    if dep_dir is None:
        raise ImportError("cannot locate dependency gen/%s" % slug)
    pkg_init = os.path.join(dep_dir, modname, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        search = [os.path.dirname(pkg_init)]
    else:
        path = os.path.join(dep_dir, modname + ".py")
        search = None
    existing = sys.modules.get(modname)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types(repo_root):
    return _load("manifest-types", "manifest_types", repo_root)


def schemas_for(manifest, *, extra=None):
    names = []
    nodes = _get(manifest, "nodes") or {}
    for uid in sorted(nodes):
        node = nodes[uid]
        if _get(node, "resource_type") == "entity":
            names.append(_get(node, "schema"))
    names.extend(extra or [])
    seen = {}
    for name in names:
        key = name.lower()
        if key not in seen:
            seen[key] = name
    return sorted(seen.values(), key=lambda n: (n.lower(), n))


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
