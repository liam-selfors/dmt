"""Manifest Types: in-memory shape of a compiled dmt model, its JSON form,
artifact metadata and node checksums. Standard library only."""

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


_DMT_VERSION = "0.1.0a2"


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
    tags: List[str] = field(default_factory=list)
    accepted_values: Optional[list] = None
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
    tags: List[str] = field(default_factory=list)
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


def _names(cls):
    return tuple(f.name for f in fields(cls))


_CHECK_FIELDS = _names(Check)
_COLUMN_FIELDS = _names(Column)
_FK_FIELDS = _names(ForeignKey)
_GRANT_FIELDS = _names(Grant)
_INDEX_FIELDS = _names(Index)
_KEY_FIELDS = _names(KeyConstraint)
_NODE_FIELDS = _names(Node)
_MANIFEST_FIELDS = _names(Manifest)

_NODE_REQUIRED = ("unique_id", "resource_type", "name", "columns")


def _plain(v):
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


def _simple_to_dict(obj, names):
    return {k: _plain(getattr(obj, k)) for k in names}


def _simple_from_dict(cls, names, d):
    return cls(**{k: _plain(d[k]) for k in names if k in d})


def _node_to_dict(n: Node) -> dict:
    return {
        "unique_id": n.unique_id,
        "resource_type": n.resource_type,
        "package": n.package,
        "name": n.name,
        "database": n.database,
        "schema": n.schema,
        "source_name": n.source_name,
        "description": n.description,
        "subject_area": n.subject_area,
        "tags": list(n.tags),
        "owner": n.owner,
        "meta": _plain(n.meta),
        "columns": [_simple_to_dict(c, _COLUMN_FIELDS) for c in n.columns],
        "primary_key": (
            None if n.primary_key is None
            else _simple_to_dict(n.primary_key, _KEY_FIELDS)
        ),
        "unique_keys": [_simple_to_dict(k, _KEY_FIELDS) for k in n.unique_keys],
        "foreign_keys": [_simple_to_dict(k, _FK_FIELDS) for k in n.foreign_keys],
        "checks": [_simple_to_dict(c, _CHECK_FIELDS) for c in n.checks],
        "indexes": [_simple_to_dict(i, _INDEX_FIELDS) for i in n.indexes],
        "physical": _plain(n.physical),
        "grants": [_simple_to_dict(g, _GRANT_FIELDS) for g in n.grants],
        "renamed_from": n.renamed_from,
        "original_file_path": n.original_file_path,
    }


_NODE_NESTED = {
    "columns": lambda v: [_simple_from_dict(Column, _COLUMN_FIELDS, c) for c in v],
    "primary_key": lambda v: (
        None if v is None else _simple_from_dict(KeyConstraint, _KEY_FIELDS, v)
    ),
    "unique_keys": lambda v: [_simple_from_dict(KeyConstraint, _KEY_FIELDS, k) for k in v],
    "foreign_keys": lambda v: [_simple_from_dict(ForeignKey, _FK_FIELDS, k) for k in v],
    "checks": lambda v: [_simple_from_dict(Check, _CHECK_FIELDS, c) for c in v],
    "indexes": lambda v: [_simple_from_dict(Index, _INDEX_FIELDS, i) for i in v],
    "grants": lambda v: [_simple_from_dict(Grant, _GRANT_FIELDS, g) for g in v],
}


def _node_from_dict(d: dict) -> Node:
    for key in _NODE_REQUIRED:
        if key not in d:
            raise ManifestFormatError(
                "node %r lacks required key %r" % (d.get("unique_id"), key)
            )
    kw = {}
    for k in _NODE_FIELDS:
        if k in d:
            conv = _NODE_NESTED.get(k)
            kw[k] = conv(d[k]) if conv is not None else _plain(d[k])
    return Node(**kw)


def manifest_to_dict(m: Manifest) -> dict:
    return {
        "metadata": _plain(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": _plain(m.defaults),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata") or {}
    version = metadata.get("dmt_schema_version")
    if version != 1:
        raise ManifestFormatError(
            "unsupported metadata.dmt_schema_version: %r (expected 1)" % (version,)
        )
    kw = {}
    for k in _MANIFEST_FIELDS:
        if k in d:
            if k == "nodes":
                kw[k] = {uid: _node_from_dict(nd) for uid, nd in d[k].items()}
            else:
                kw[k] = _plain(d[k])
    return Manifest(**kw)


def write_manifest(m: Manifest, path: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise ManifestFormatError("%s: cannot read manifest: %s" % (path, e))
    except ValueError as e:
        raise ManifestFormatError("%s: invalid JSON: %s" % (path, e))
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as e:
        raise ManifestFormatError("%s: %s" % (path, e))


def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    del d["original_file_path"]
    canonical = json.dumps(
        d, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def relation_key(n: Node) -> str:
    key = "%s.%s" % (n.schema, n.name)
    if n.database:
        key = "%s.%s" % (n.database, key)
    return key.lower()


def new_metadata() -> dict:
    return {
        "dmt_schema_version": 1,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }


def dmt_version() -> str:
    return _DMT_VERSION
