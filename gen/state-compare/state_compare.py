"""State Compare: node-level comparison of two manifests by checksum."""

import importlib.util
import os
import sys
from dataclasses import dataclass
from typing import Tuple

_DEP_SLUG = "manifest-types"
_DEP_MODULE = "manifest_types"
_LOADED = {}


@dataclass(frozen=True)
class StateDiff:
    new: Tuple[str, ...] = ()
    modified: Tuple[str, ...] = ()
    removed: Tuple[str, ...] = ()
    unchanged: Tuple[str, ...] = ()


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return parent
        here = parent


def _dep_dir(repo_root):
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", _DEP_SLUG)
        if os.path.isdir(candidate):
            return candidate
    return os.path.join(_tool_root(), "gen", _DEP_SLUG)


def _load_dep(repo_root):
    dep_dir = os.path.abspath(_dep_dir(repo_root))
    flat = os.path.join(dep_dir, _DEP_MODULE + ".py")
    if os.path.isfile(flat):
        path = flat
        search = None
    else:
        pkg_dir = os.path.join(dep_dir, _DEP_MODULE)
        path = os.path.join(pkg_dir, "__init__.py")
        search = [pkg_dir]
    if path in _LOADED:
        return _LOADED[path]
    load_name = "_state_compare_dep_%s_%x" % (_DEP_MODULE, abs(hash(path)))
    spec = importlib.util.spec_from_file_location(
        load_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[load_name] = module
    spec.loader.exec_module(module)
    _LOADED[path] = module
    return module


def compare(current, previous, *, repo_root: str = None) -> StateDiff:
    mt = _load_dep(repo_root)
    cur_nodes = _get(current, "nodes")
    prev_nodes = _get(previous, "nodes")
    new = []
    modified = []
    unchanged = []
    removed = []
    for uid, node in cur_nodes.items():
        if uid not in prev_nodes:
            new.append(uid)
        elif mt.node_checksum(node) != mt.node_checksum(prev_nodes[uid]):
            modified.append(uid)
        else:
            unchanged.append(uid)
    for uid in prev_nodes:
        if uid not in cur_nodes:
            removed.append(uid)
    return StateDiff(
        new=tuple(sorted(new)),
        modified=tuple(sorted(modified)),
        removed=tuple(sorted(removed)),
        unchanged=tuple(sorted(unchanged)),
    )


def load_state(state_dir: str, *, repo_root: str = None):
    mt = _load_dep(repo_root)
    return mt.read_manifest(os.path.join(state_dir, "manifest.json"))
