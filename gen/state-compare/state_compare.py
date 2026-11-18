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
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_manifest_types(repo_root):
    rel = os.path.join("gen", _DEP_SLUG)
    base = None
    if repo_root is not None and os.path.isdir(os.path.join(repo_root, rel)):
        base = os.path.join(repo_root, rel)
    else:
        base = os.path.join(_tool_root(), rel)
    path = os.path.join(base, _DEP_MODULE + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, _DEP_MODULE, "__init__.py")
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def compare(current, previous, *, repo_root: str = None) -> StateDiff:
    mt = _load_manifest_types(repo_root)
    node_checksum = _get(mt, "node_checksum")
    cur_nodes = _get(current, "nodes")
    prev_nodes = _get(previous, "nodes")
    new, modified, unchanged = [], [], []
    for uid, node in cur_nodes.items():
        if uid not in prev_nodes:
            new.append(uid)
        elif node_checksum(node) != node_checksum(prev_nodes[uid]):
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
    mt = _load_manifest_types(repo_root)
    read_manifest = _get(mt, "read_manifest")
    return read_manifest(os.path.join(state_dir, "manifest.json"))
