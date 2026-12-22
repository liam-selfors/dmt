"""Manifest types: in-memory model shapes, JSON round trip, metadata, checksums."""

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


class ManifestFormatError(ValueError):
    """Raised when a manifest document or file is not readable."""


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
    api: Optional[Dict[str, Any]] = None


_NAMES = {cls: tuple(f.name for f in fields(cls))
          for cls in (Check, Column, ForeignKey, Grant, Index, KeyConstraint, Node)}

_NODE_LISTS = {
    "columns": Column,
    "unique_keys": KeyConstraint,
    "foreign_keys": ForeignKey,
    "checks": Check,
    "indexes": Index,
    "grants": Grant,
}

_NODE_REQUIRED = ("unique_id", "resource_type", "name", "columns")


def _plain(v):
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def _simple_to_dict(obj) -> dict:
    return {name: _plain(getattr(obj, name)) for name in _NAMES[type(obj)]}


def _simple_from_dict(cls, d: dict):
    return cls(**{name: _plain(d[name]) for name in _NAMES[cls] if name in d})


def _node_to_dict(n: Node) -> dict:
    out = {}
    for name in _NAMES[Node]:
        value = getattr(n, name)
        if name in _NODE_LISTS:
            out[name] = [_simple_to_dict(x) for x in value]
        elif name == "primary_key":
            out[name] = None if value is None else _simple_to_dict(value)
        else:
            out[name] = _plain(value)
    return out


def _node_from_dict(key: str, d: dict) -> Node:
    for req in _NODE_REQUIRED:
        if req not in d:
            raise ManifestFormatError(f"node {key!r} lacks required key {req!r}")
    kwargs = {}
    for name in _NAMES[Node]:
        if name not in d:
            continue
        value = d[name]
        if name in _NODE_LISTS:
            cls = _NODE_LISTS[name]
            kwargs[name] = [_simple_from_dict(cls, x) for x in value]
        elif name == "primary_key":
            kwargs[name] = None if value is None else _simple_from_dict(KeyConstraint, value)
        else:
            kwargs[name] = _plain(value)
    return Node(**kwargs)


def manifest_to_dict(m: Manifest) -> dict:
    out = {
        "metadata": _plain(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": _plain(m.defaults),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }
    if m.api is not None:
        out["api"] = _plain(m.api)
    return out


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata") or {}
    version = metadata.get("dmt_schema_version")
    if version != 1:
        raise ManifestFormatError(
            f"unsupported dmt_schema_version {version!r} (expected 1)")
    nodes = {uid: _node_from_dict(uid, nd) for uid, nd in (d.get("nodes") or {}).items()}
    return Manifest(
        metadata=_plain(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=_plain(d.get("defaults") or {}),
        nodes=nodes,
        api=_plain(d.get("api")),
    )


def write_manifest(m: Manifest, path: str) -> None:
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.loads(fh.read())
    except FileNotFoundError:
        raise ManifestFormatError(f"{path}: manifest file not found") from None
    except ValueError as exc:
        raise ManifestFormatError(f"{path}: invalid JSON: {exc}") from None
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as exc:
        raise ManifestFormatError(f"{path}: {exc}") from None


def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    d.pop("original_file_path", None)
    text = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = f"{n.schema}.{n.name}".lower()
    if n.database:
        key = f"{n.database}".lower() + "." + key
    return key


def dmt_version() -> str:
    return "0.1.0a6"


def new_metadata() -> dict:
    return {
        "dmt_schema_version": 1,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }
