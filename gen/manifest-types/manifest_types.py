"""In-memory shape of a compiled dmt model, its JSON form, artifact
metadata, node checksums and relation keys."""

import datetime
import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


_DMT_VERSION = "0.1.0a3"


class ManifestFormatError(ValueError):
    """A manifest document or file is not in the supported format."""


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


_MANIFEST_SCALAR_KEYS = ("metadata", "project_name", "target_name",
                         "adapter_type", "defaults")
_REQUIRED_NODE_KEYS = ("unique_id", "resource_type", "name", "columns")


def _plain(v):
    if hasattr(v, "__dataclass_fields__"):
        return {k: _plain(getattr(v, k)) for k in type(v).__dataclass_fields__}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    return v


def _build(cls, d):
    names = cls.__dataclass_fields__
    return cls(**{k: d[k] for k in names if k in d})


def manifest_to_dict(m: Manifest) -> dict:
    d = {k: _plain(getattr(m, k)) for k in _MANIFEST_SCALAR_KEYS}
    d["nodes"] = {uid: _plain(m.nodes[uid]) for uid in sorted(m.nodes)}
    if m.api is not None:
        d["api"] = _plain(m.api)
    return d


def _node_from_dict(d: dict) -> Node:
    for key in _REQUIRED_NODE_KEYS:
        if key not in d:
            raise ManifestFormatError(
                f"node {d.get('unique_id')!r} lacks required key {key!r}")
    n = _build(Node, d)
    n.columns = [_build(Column, c) for c in n.columns]
    if n.primary_key is not None:
        n.primary_key = _build(KeyConstraint, n.primary_key)
    n.unique_keys = [_build(KeyConstraint, k) for k in n.unique_keys]
    n.foreign_keys = [_build(ForeignKey, k) for k in n.foreign_keys]
    n.checks = [_build(Check, c) for c in n.checks]
    n.indexes = [_build(Index, i) for i in n.indexes]
    n.grants = [_build(Grant, g) for g in n.grants]
    return n


def manifest_from_dict(d: dict) -> Manifest:
    version = (d.get("metadata") or {}).get("dmt_schema_version")
    if version != 1:
        raise ManifestFormatError(
            f"unsupported metadata.dmt_schema_version: {version!r} (expected 1)")
    m = Manifest(**{k: d[k] for k in _MANIFEST_SCALAR_KEYS if k in d})
    m.nodes = {uid: _node_from_dict(nd) for uid, nd in (d.get("nodes") or {}).items()}
    m.api = d.get("api")
    return m


def write_manifest(m: Manifest, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return manifest_from_dict(data)
    except (OSError, ValueError) as exc:
        raise ManifestFormatError(f"{path}: {exc}") from exc


def node_checksum(n: Node) -> str:
    d = _plain(n)
    d.pop("original_file_path")
    canonical = json.dumps(d, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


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
        "dmt_schema_version": 1,
        "dmt_version": dmt_version(),
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }
