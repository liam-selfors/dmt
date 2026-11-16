"""Manifest types: the in-memory shape of a compiled dmt model, its JSON
round trip, artifact metadata, manifest file I/O, node checksums and
relation keys."""

import dataclasses
import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


_DMT_VERSION = "0.1.0"
_SCHEMA_VERSION = 1


class ManifestFormatError(ValueError):
    """Raised when a manifest document or file is not readable."""


@dataclass(eq=True)
class Check:
    name: Optional[str] = None
    expression: Optional[str] = None
    enforcement: Optional[str] = None


@dataclass(eq=True)
class Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: Optional[bool] = None
    default: Any = None
    identity: Optional[bool] = None
    description: Optional[str] = None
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
    on_delete: Optional[str] = None
    on_update: Optional[str] = None
    cardinality: Optional[str] = None
    optional: Optional[bool] = None
    enforcement: Optional[str] = None


@dataclass(eq=True)
class Grant:
    privilege: Optional[str] = None
    to: List[str] = field(default_factory=list)


@dataclass(eq=True)
class Index:
    name: Optional[str] = None
    columns: List[str] = field(default_factory=list)
    unique: Optional[bool] = None


@dataclass(eq=True)
class KeyConstraint:
    name: Optional[str] = None
    columns: List[str] = field(default_factory=list)
    enforcement: Optional[str] = None


@dataclass(eq=True)
class Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: Optional[str] = None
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


_REQUIRED_NODE_KEYS = ("unique_id", "resource_type", "name", "columns")


def _field_names(cls):
    return [f.name for f in dataclasses.fields(cls)]


_FIELDS = {
    cls: _field_names(cls)
    for cls in (Check, Column, ForeignKey, Grant, Index, KeyConstraint, Node, Manifest)
}


def _build(cls, d):
    names = _FIELDS[cls]
    return cls(**{k: d[k] for k in names if k in d})


def _node_to_dict(n: Node) -> dict:
    return dataclasses.asdict(n)


def _node_from_dict(d: dict) -> Node:
    for key in _REQUIRED_NODE_KEYS:
        if key not in d:
            raise ManifestFormatError(
                "node %r lacks required key %r" % (d.get("unique_id"), key)
            )
    kwargs = {k: d[k] for k in _FIELDS[Node] if k in d}
    kwargs["columns"] = [_build(Column, c) for c in d["columns"]]
    if kwargs.get("primary_key") is not None:
        kwargs["primary_key"] = _build(KeyConstraint, kwargs["primary_key"])
    if "unique_keys" in kwargs:
        kwargs["unique_keys"] = [_build(KeyConstraint, x) for x in kwargs["unique_keys"]]
    if "foreign_keys" in kwargs:
        kwargs["foreign_keys"] = [_build(ForeignKey, x) for x in kwargs["foreign_keys"]]
    if "checks" in kwargs:
        kwargs["checks"] = [_build(Check, x) for x in kwargs["checks"]]
    if "indexes" in kwargs:
        kwargs["indexes"] = [_build(Index, x) for x in kwargs["indexes"]]
    if "grants" in kwargs:
        kwargs["grants"] = [_build(Grant, x) for x in kwargs["grants"]]
    return Node(**kwargs)


def manifest_to_dict(m: Manifest) -> dict:
    return {
        "metadata": json.loads(json.dumps(m.metadata)),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": json.loads(json.dumps(m.defaults)),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata", {})
    version = metadata.get("dmt_schema_version")
    if version != _SCHEMA_VERSION:
        raise ManifestFormatError(
            "unsupported dmt_schema_version: %r (expected 1)" % (version,)
        )
    kwargs = {k: d[k] for k in _FIELDS[Manifest] if k in d}
    kwargs["nodes"] = {
        uid: _node_from_dict(nd) for uid, nd in d.get("nodes", {}).items()
    }
    return Manifest(**kwargs)


def write_manifest(m: Manifest, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        raise ManifestFormatError("manifest file not found: %s" % path)
    except json.JSONDecodeError as exc:
        raise ManifestFormatError("invalid JSON in manifest %s: %s" % (path, exc))
    return manifest_from_dict(data)


def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    d.pop("original_file_path", None)
    canonical = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = ("%s.%s" % (n.schema, n.name)).lower()
    if n.database is not None:
        key = n.database.lower() + "." + key
    return key


def dmt_version() -> str:
    return _DMT_VERSION


def new_metadata() -> dict:
    return {
        "dmt_schema_version": _SCHEMA_VERSION,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }


__all__ = [
    "Check",
    "Column",
    "ForeignKey",
    "Grant",
    "Index",
    "KeyConstraint",
    "Node",
    "Manifest",
    "ManifestFormatError",
    "manifest_to_dict",
    "manifest_from_dict",
    "write_manifest",
    "read_manifest",
    "node_checksum",
    "relation_key",
    "new_metadata",
    "dmt_version",
]
