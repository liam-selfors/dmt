"""Manifest types: in-memory shape of a compiled dmt model, its JSON form,
artifact metadata, node checksums and relation keys."""

import datetime
import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

_DMT_VERSION = "0.1.0a4"
_SCHEMA_VERSION = 1
_REQUIRED_NODE_KEYS = ("unique_id", "resource_type", "name", "columns")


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


_FIELDS = {
    cls: tuple(cls.__dataclass_fields__)
    for cls in (Check, Column, ForeignKey, Grant, Index, KeyConstraint, Node, Manifest)
}

_NODE_LISTS = (
    ("unique_keys", KeyConstraint),
    ("foreign_keys", ForeignKey),
    ("checks", Check),
    ("indexes", Index),
    ("grants", Grant),
)


def _plain(v):
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    names = _FIELDS.get(type(v))
    if names is None:
        return v
    return {k: _plain(getattr(v, k)) for k in names}


def _pick(cls, d):
    return {k: d[k] for k in _FIELDS[cls] if k in d}


def _build(cls, d):
    return cls(**_pick(cls, d))


def manifest_to_dict(m: Manifest) -> dict:
    d = _plain(m)
    d["nodes"] = {uid: d["nodes"][uid] for uid in sorted(d["nodes"])}
    return d


def _node_from_dict(uid, nd) -> Node:
    for key in _REQUIRED_NODE_KEYS:
        if key not in nd:
            raise ManifestFormatError(f"node {uid!r} lacks required key {key!r}")
    kw = _pick(Node, nd)
    kw["columns"] = [_build(Column, c) for c in nd["columns"]]
    pk = kw.get("primary_key")
    kw["primary_key"] = None if pk is None else _build(KeyConstraint, pk)
    for key, cls in _NODE_LISTS:
        kw[key] = [_build(cls, x) for x in nd.get(key, [])]
    return Node(**kw)


def manifest_from_dict(d: dict) -> Manifest:
    version = d.get("metadata", {}).get("dmt_schema_version")
    if version != _SCHEMA_VERSION:
        raise ManifestFormatError(f"unsupported dmt_schema_version: {version!r}")
    kw = _pick(Manifest, d)
    kw["nodes"] = {uid: _node_from_dict(uid, nd) for uid, nd in d.get("nodes", {}).items()}
    return Manifest(**kw)


def write_manifest(m: Manifest, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return manifest_from_dict(data)
    except (OSError, ValueError) as e:
        raise ManifestFormatError(f"{path}: {e}") from e


def node_checksum(n: Node) -> str:
    d = _plain(n)
    d.pop("original_file_path")
    canonical = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = f"{n.schema}.{n.name}".lower()
    if n.database:
        key = f"{n.database}.".lower() + key
    return key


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
