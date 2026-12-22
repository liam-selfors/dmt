"""Manifest types: in-memory shape of a compiled dmt model, its JSON form,
artifact metadata, node checksums and relation keys."""

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


class ManifestFormatError(ValueError):
    """Raised when a manifest document or file is malformed."""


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


_FIELD_NAMES = {
    cls: tuple(f.name for f in fields(cls))
    for cls in (Check, Column, ForeignKey, Grant, Index, KeyConstraint, Node, Manifest)
}

_NODE_LISTS = (
    ("unique_keys", KeyConstraint),
    ("foreign_keys", ForeignKey),
    ("checks", Check),
    ("indexes", Index),
    ("grants", Grant),
)

_REQUIRED_NODE_KEYS = ("unique_id", "resource_type", "name", "columns")


def dmt_version() -> str:
    return "0.1.0a5"


def new_metadata() -> dict:
    return {
        "dmt_schema_version": 1,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }


def _plain(value):
    names = _FIELD_NAMES.get(type(value))
    if names is not None:
        return {name: _plain(getattr(value, name)) for name in names}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


def _node_to_dict(n: Node) -> dict:
    return _plain(n)


def manifest_to_dict(m: Manifest) -> dict:
    return {
        "metadata": m.metadata,
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": m.defaults,
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }


def _build(cls, d):
    return cls(**{k: d[k] for k in _FIELD_NAMES[cls] if k in d})


def _node_from_dict(key, d) -> Node:
    missing = [k for k in _REQUIRED_NODE_KEYS if k not in d]
    if missing:
        raise ManifestFormatError(
            "node %r lacks required key(s): %s" % (key, ", ".join(missing))
        )
    kwargs = {k: d[k] for k in _FIELD_NAMES[Node] if k in d}
    kwargs["columns"] = [_build(Column, c) for c in d["columns"]]
    for name, cls in _NODE_LISTS:
        if name in d:
            kwargs[name] = [_build(cls, item) for item in d[name]]
    if d.get("primary_key") is not None:
        kwargs["primary_key"] = _build(KeyConstraint, d["primary_key"])
    return Node(**kwargs)


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata") or {}
    if "dmt_schema_version" not in metadata:
        raise ManifestFormatError("metadata.dmt_schema_version is missing")
    version = metadata["dmt_schema_version"]
    if version != 1:
        raise ManifestFormatError(
            "unsupported metadata.dmt_schema_version %r (expected 1)" % (version,)
        )
    kwargs = {k: d[k] for k in _FIELD_NAMES[Manifest] if k in d}
    kwargs["nodes"] = {
        key: _node_from_dict(key, nd) for key, nd in (d.get("nodes") or {}).items()
    }
    return Manifest(**kwargs)


def write_manifest(m: Manifest, path: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except OSError as exc:
        raise ManifestFormatError("cannot read manifest %s: %s" % (path, exc)) from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ManifestFormatError("invalid JSON in manifest %s: %s" % (path, exc)) from exc
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as exc:
        raise ManifestFormatError("%s: %s" % (path, exc)) from exc


def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    del d["original_file_path"]
    canonical = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = "%s.%s" % (n.schema, n.name)
    if n.database:
        key = "%s.%s" % (n.database, key)
    return key.lower()
