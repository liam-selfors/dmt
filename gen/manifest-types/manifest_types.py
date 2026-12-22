"""Manifest types: the in-memory shape of a compiled dmt model, its JSON
form, artifact metadata, node checksums and relation keys."""

import dataclasses
import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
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

_DMT_VERSION = "0.1.0a7"
_SCHEMA_VERSION = 1


class ManifestFormatError(ValueError):
    """A manifest document or file is not in the expected format."""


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


def _names(cls):
    return tuple(f.name for f in dataclasses.fields(cls))


_CHECK_FIELDS = _names(Check)
_COLUMN_FIELDS = _names(Column)
_FK_FIELDS = _names(ForeignKey)
_GRANT_FIELDS = _names(Grant)
_INDEX_FIELDS = _names(Index)
_KEY_FIELDS = _names(KeyConstraint)
_NODE_FIELDS = _names(Node)

_NODE_NESTED_LISTS = {
    "columns": (Column, _COLUMN_FIELDS),
    "unique_keys": (KeyConstraint, _KEY_FIELDS),
    "foreign_keys": (ForeignKey, _FK_FIELDS),
    "checks": (Check, _CHECK_FIELDS),
    "indexes": (Index, _INDEX_FIELDS),
    "grants": (Grant, _GRANT_FIELDS),
}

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
    out = {}
    for k in _NODE_FIELDS:
        v = getattr(n, k)
        if k in _NODE_NESTED_LISTS:
            names = _NODE_NESTED_LISTS[k][1]
            out[k] = [_simple_to_dict(x, names) for x in v]
        elif k == "primary_key":
            out[k] = None if v is None else _simple_to_dict(v, _KEY_FIELDS)
        else:
            out[k] = _plain(v)
    return out


def _node_from_dict(uid, d: dict) -> Node:
    for k in _NODE_REQUIRED:
        if k not in d:
            raise ManifestFormatError(
                "node %r lacks required key %r" % (uid, k)
            )
    kwargs = {}
    for k in _NODE_FIELDS:
        if k not in d:
            continue
        v = d[k]
        if k in _NODE_NESTED_LISTS:
            cls, names = _NODE_NESTED_LISTS[k]
            kwargs[k] = [_simple_from_dict(cls, names, x) for x in v]
        elif k == "primary_key":
            kwargs[k] = (
                None if v is None
                else _simple_from_dict(KeyConstraint, _KEY_FIELDS, v)
            )
        else:
            kwargs[k] = _plain(v)
    return Node(**kwargs)


def manifest_to_dict(m: Manifest) -> dict:
    return {
        "metadata": _plain(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": _plain(m.defaults),
        "nodes": {k: _node_to_dict(m.nodes[k]) for k in sorted(m.nodes)},
    }


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata", {})
    version = metadata.get("dmt_schema_version")
    if version != _SCHEMA_VERSION:
        raise ManifestFormatError(
            "unsupported or missing dmt_schema_version: expected %d, found %r"
            % (_SCHEMA_VERSION, version)
        )
    return Manifest(
        metadata=_plain(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=_plain(d.get("defaults", {})),
        nodes={uid: _node_from_dict(uid, nd)
               for uid, nd in d.get("nodes", {}).items()},
    )


def write_manifest(m: Manifest, path: str) -> None:
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise ManifestFormatError(
            "%s: cannot read manifest: %s" % (path, e)
        ) from None
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as e:
        raise ManifestFormatError("%s: %s" % (path, e)) from None


def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    del d["original_file_path"]
    canonical = json.dumps(
        d, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def relation_key(n: Node) -> str:
    key = ("%s.%s" % (n.schema, n.name)).lower()
    if n.database:
        key = n.database.lower() + "." + key
    return key


def new_metadata() -> dict:
    return {
        "dmt_schema_version": _SCHEMA_VERSION,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "invocation_id": str(uuid.uuid4()),
    }


def dmt_version() -> str:
    return _DMT_VERSION
