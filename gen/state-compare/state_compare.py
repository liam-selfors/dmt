"""State Compare: node-level comparison of two manifests by checksum."""

import importlib.util
import os
import sys
from dataclasses import dataclass
from typing import Tuple

_DEP_SLUG = "manifest-types"
_DEP_MODULE = "manifest_types"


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
            return None
        here = parent


def _dep_dir(repo_root):
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", _DEP_SLUG)
        if os.path.isdir(candidate):
            return candidate
    root = _tool_root()
    return os.path.join(root, "gen", _DEP_SLUG)


def _load_dep(repo_root):
    base = _dep_dir(repo_root)
    path = os.path.join(base, _DEP_MODULE + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, _DEP_MODULE, "__init__.py")
    real = os.path.realpath(path)
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def compare(current, previous, *, repo_root: str = None) -> StateDiff:
    mt = _load_dep(repo_root)
    cur_nodes = _get(current, "nodes")
    prev_nodes = _get(previous, "nodes")
    new, modified, unchanged = [], [], []
    for uid, node in cur_nodes.items():
        if uid not in prev_nodes:
            new.append(uid)
        elif mt.node_checksum(node) != mt.node_checksum(prev_nodes[uid]):
            modified.append(uid)
        else:
            unchanged.append(uid)
    removed = [uid for uid in prev_nodes if uid not in cur_nodes]
    return StateDiff(
        new=tuple(sorted(new)),
        modified=tuple(sorted(modified)),
        removed=tuple(sorted(removed)),
        unchanged=tuple(sorted(unchanged)),
    )


def load_state(state_dir: str, *, repo_root: str = None):
    mt = _load_dep(repo_root)
    return mt.read_manifest(os.path.join(state_dir, "manifest.json"))
