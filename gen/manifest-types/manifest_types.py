"""Manifest types: in-memory model shapes, JSON round trip, artifact metadata,
manifest files, node checksums and relation keys for dmt."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field, fields
from typing import Any, Dict, List, Optional

_DMT_VERSION = "0.1.0"
_SCHEMA_VERSION = 1


class ManifestFormatError(ValueError):
    """Raised when a manifest document or file cannot be read."""


@dataclass(eq=True)
class Check:
    name: Optional[str] = None
    expression: Optional[str] = None
    enforcement: str = "auto"


@dataclass(eq=True)
class Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: List[Any] = field(default_factory=list)
    accepted_values: Optional[List[Any]] = None
    meta: Dict[str, Any] = field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclass(eq=True)
class ForeignKey:
    name: Optional[str] = None
    columns: List[str] = field(default_factory=list)
    ref_unique_id: Optional[str] = None
    referenced_columns: List[str] = field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass(eq=True)
class Grant:
    privilege: Optional[str] = None
    to: List[str] = field(default_factory=list)


@dataclass(eq=True)
class Index:
    name: Optional[str] = None
    columns: List[str] = field(default_factory=list)
    unique: bool = False


@dataclass(eq=True)
class KeyConstraint:
    name: Optional[str] = None
    columns: List[str] = field(default_factory=list)
    enforcement: str = "auto"


@dataclass(eq=True)
class Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Optional[str] = None
    tags: List[Any] = field(default_factory=list)
    owner: Optional[str] = None
    meta: Dict[str, Any] = field(default_factory=dict)
    columns: List[Column] = field(default_factory=list)
    primary_key: Optional[KeyConstraint] = None
    unique_keys: List[KeyConstraint] = field(default_factory=list)
    foreign_keys: List[ForeignKey] = field(default_factory=list)
    checks: List[Check] = field(default_factory=list)
    indexes: List[Index] = field(default_factory=list)
    physical: Dict[str, Any] = field(default_factory=dict)
    grants: List[Grant] = field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclass(eq=True)
class Manifest:
    metadata: Dict[str, Any] = field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: Dict[str, Any] = field(default_factory=dict)
    nodes: Dict[str, Node] = field(default_factory=dict)


_FIELD_NAMES: Dict[type, tuple] = {
    cls: tuple(f.name for f in fields(cls))
    for cls in (Check, Column, ForeignKey, Grant, Index, KeyConstraint, Node, Manifest)
}

_NESTED_LISTS = {
    "columns": Column,
    "unique_keys": KeyConstraint,
    "foreign_keys": ForeignKey,
    "checks": Check,
    "indexes": Index,
    "grants": Grant,
}

_NODE_REQUIRED = ("unique_id", "resource_type", "name", "columns")


def dmt_version() -> str:
    return _DMT_VERSION


def new_metadata() -> dict:
    now = datetime.datetime.now(datetime.timezone.utc)
    return {
        "dmt_schema_version": _SCHEMA_VERSION,
        "dmt_version": dmt_version(),
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }


# ---------------------------------------------------------------------------
# to dict


def _simple_to_dict(obj: Any) -> dict:
    return {name: getattr(obj, name) for name in _FIELD_NAMES[type(obj)]}


def _node_to_dict(n: Node) -> dict:
    out: Dict[str, Any] = {}
    for name in _FIELD_NAMES[Node]:
        value = getattr(n, name)
        if name in _NESTED_LISTS:
            value = [_simple_to_dict(item) for item in value]
        elif name == "primary_key":
            value = None if value is None else _simple_to_dict(value)
        out[name] = value
    return out


def manifest_to_dict(m: Manifest) -> dict:
    return {
        "metadata": dict(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": dict(m.defaults),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }


# ---------------------------------------------------------------------------
# from dict


def _simple_from_dict(cls: type, d: dict) -> Any:
    return cls(**{name: d[name] for name in _FIELD_NAMES[cls] if name in d})


def _node_from_dict(d: dict) -> Node:
    missing = [key for key in _NODE_REQUIRED if key not in d]
    if missing:
        raise ManifestFormatError(
            "node %r lacks required key(s): %s"
            % (d.get("unique_id"), ", ".join(missing))
        )
    kwargs: Dict[str, Any] = {}
    for name in _FIELD_NAMES[Node]:
        if name not in d:
            continue
        value = d[name]
        if name in _NESTED_LISTS:
            cls = _NESTED_LISTS[name]
            value = [_simple_from_dict(cls, item) for item in value]
        elif name == "primary_key":
            value = None if value is None else _simple_from_dict(KeyConstraint, value)
        kwargs[name] = value
    return Node(**kwargs)


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata") or {}
    version = metadata.get("dmt_schema_version")
    if "dmt_schema_version" not in metadata or version != _SCHEMA_VERSION:
        raise ManifestFormatError(
            "unsupported dmt_schema_version: %r (expected %d)" % (version, _SCHEMA_VERSION)
        )
    nodes = {uid: _node_from_dict(nd) for uid, nd in (d.get("nodes") or {}).items()}
    return Manifest(
        metadata=dict(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=dict(d.get("defaults") or {}),
        nodes=nodes,
    )


# ---------------------------------------------------------------------------
# files


def write_manifest(m: Manifest, path: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ManifestFormatError("%s: cannot read manifest: %s" % (path, exc)) from exc
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as exc:
        raise ManifestFormatError("%s: %s" % (path, exc)) from exc


# ---------------------------------------------------------------------------
# checksums and keys


def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    del d["original_file_path"]
    canonical = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = ("%s.%s" % (n.schema, n.name)).lower()
    if n.database:
        key = n.database.lower() + "." + key
    return key


__all__ = [
    "Check",
    "Column",
    "ForeignKey",
    "Grant",
    "Index",
    "KeyConstraint",
    "Manifest",
    "ManifestFormatError",
    "Node",
    "dmt_version",
    "manifest_from_dict",
    "manifest_to_dict",
    "new_metadata",
    "node_checksum",
    "read_manifest",
    "relation_key",
    "write_manifest",
]
