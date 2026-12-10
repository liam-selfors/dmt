"""Manifest types: in-memory model shapes, JSON round trip, metadata, checksums."""

import dataclasses
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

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

_DMT_VERSION = "0.1.0a1"
_SCHEMA_VERSION = 1
_REQUIRED_NODE_KEYS = ("unique_id", "resource_type", "name", "columns")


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


_FIELD_NAMES: Dict[type, tuple] = {}


def _field_names(cls: type) -> tuple:
    names = _FIELD_NAMES.get(cls)
    if names is None:
        names = tuple(f.name for f in dataclasses.fields(cls))
        _FIELD_NAMES[cls] = names
    return names


def _to_plain(value: Any) -> Any:
    if dataclasses.is_dataclass(value):
        return {name: _to_plain(getattr(value, name)) for name in _field_names(type(value))}
    if isinstance(value, list):
        return [_to_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_plain(v) for k, v in value.items()}
    return value


def _known(cls: type, d: dict) -> dict:
    return {name: d[name] for name in _field_names(cls) if name in d}


def _build(cls: type, d: dict) -> Any:
    return cls(**_known(cls, d))


def _node_from_dict(nd: dict) -> Node:
    for key in _REQUIRED_NODE_KEYS:
        if key not in nd:
            raise ManifestFormatError(
                f"node {nd.get('unique_id')!r} lacks required key {key!r}"
            )
    kw = _known(Node, nd)
    kw["columns"] = [_build(Column, c) for c in nd["columns"]]
    pk = nd.get("primary_key")
    kw["primary_key"] = None if pk is None else _build(KeyConstraint, pk)
    kw["unique_keys"] = [_build(KeyConstraint, x) for x in nd.get("unique_keys", [])]
    kw["foreign_keys"] = [_build(ForeignKey, x) for x in nd.get("foreign_keys", [])]
    kw["checks"] = [_build(Check, x) for x in nd.get("checks", [])]
    kw["indexes"] = [_build(Index, x) for x in nd.get("indexes", [])]
    kw["grants"] = [_build(Grant, x) for x in nd.get("grants", [])]
    return Node(**kw)


def manifest_to_dict(m: Manifest) -> dict:
    d = _to_plain(m)
    d["nodes"] = {uid: d["nodes"][uid] for uid in sorted(d["nodes"])}
    return d


def manifest_from_dict(d: dict) -> Manifest:
    version = d.get("metadata", {}).get("dmt_schema_version")
    if version != _SCHEMA_VERSION:
        raise ManifestFormatError(
            f"unsupported dmt_schema_version {version!r} (expected {_SCHEMA_VERSION})"
        )
    kw = _known(Manifest, d)
    kw["nodes"] = {uid: _node_from_dict(nd) for uid, nd in d.get("nodes", {}).items()}
    return Manifest(**kw)


def write_manifest(m: Manifest, path: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    p.write_bytes(text.encode("utf-8"))


def read_manifest(path: str) -> Manifest:
    try:
        raw = Path(path).read_bytes()
    except FileNotFoundError as exc:
        raise ManifestFormatError(f"{path}: manifest file not found") from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ManifestFormatError(f"{path}: invalid JSON: {exc}") from exc
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as exc:
        raise ManifestFormatError(f"{path}: {exc}") from exc


def node_checksum(n: Node) -> str:
    d = _to_plain(n)
    d.pop("original_file_path")
    canonical = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = f"{n.schema}.{n.name}"
    if n.database:
        key = f"{n.database}.{key}"
    return key.lower()


def new_metadata() -> dict:
    return {
        "dmt_schema_version": _SCHEMA_VERSION,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }


def dmt_version() -> str:
    return _DMT_VERSION
