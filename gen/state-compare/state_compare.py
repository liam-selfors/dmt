"""State Compare: node-level comparison of two manifests by checksum."""

import importlib.util
import os
import sys
from dataclasses import dataclass
from typing import Tuple

__all__ = ["StateDiff", "compare", "load_state"]


@dataclass(frozen=True)
class StateDiff:
    new: Tuple[str, ...] = ()
    modified: Tuple[str, ...] = ()
    removed: Tuple[str, ...] = ()
    unchanged: Tuple[str, ...] = ()


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_dep(repo_root, slug, module_name):
    rel = os.path.join("gen", slug)
    base = None
    if repo_root is not None and os.path.isdir(os.path.join(repo_root, rel)):
        base = os.path.join(repo_root, rel)
    else:
        root = _tool_root()
        if root is not None:
            base = os.path.join(root, rel)
    pkg_init = os.path.join(base, module_name, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        search = [os.path.join(base, module_name)]
    else:
        path = os.path.join(base, module_name + ".py")
        search = None
    path = os.path.abspath(path)
    existing = sys.modules.get(module_name)
    if existing is not None and os.path.abspath(
        getattr(existing, "__file__", "") or ""
    ) == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _manifest_types(repo_root):
    return _load_dep(repo_root, "manifest-types", "manifest_types")


def _nodes(m):
    nodes = _get(m, "nodes")
    return nodes or {}


def compare(current, previous, *, repo_root: str = None) -> StateDiff:
    mt = _manifest_types(repo_root)
    cur = _nodes(current)
    prev = _nodes(previous)
    new, modified, removed, unchanged = [], [], [], []
    for uid, node in cur.items():
        if uid not in prev:
            new.append(uid)
        elif mt.node_checksum(node) != mt.node_checksum(prev[uid]):
            modified.append(uid)
        else:
            unchanged.append(uid)
    for uid in prev:
        if uid not in cur:
            removed.append(uid)
    return StateDiff(
        new=tuple(sorted(set(new))),
        modified=tuple(sorted(set(modified))),
        removed=tuple(sorted(set(removed))),
        unchanged=tuple(sorted(set(unchanged))),
    )


def load_state(state_dir: str, *, repo_root: str = None):
    mt = _manifest_types(repo_root)
    return mt.read_manifest(os.path.join(state_dir, "manifest.json"))
