"""Manifest Types: in-memory shape of a compiled dmt model and its JSON form."""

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
    "Manifest",
    "Node",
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


class ManifestFormatError(ValueError):
    """Raised when a manifest document or file is not in the expected format."""


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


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


def _field_names(cls):
    return tuple(f.name for f in dataclasses.fields(cls))


_CHECK_FIELDS = _field_names(Check)
_COLUMN_FIELDS = _field_names(Column)
_FK_FIELDS = _field_names(ForeignKey)
_GRANT_FIELDS = _field_names(Grant)
_INDEX_FIELDS = _field_names(Index)
_KEY_FIELDS = _field_names(KeyConstraint)

_NODE_SCALAR_FIELDS = (
    "unique_id",
    "resource_type",
    "package",
    "name",
    "database",
    "schema",
    "source_name",
    "description",
    "subject_area",
    "tags",
    "owner",
    "meta",
)
_NODE_TAIL_FIELDS = ("physical",)
_NODE_REQUIRED = ("unique_id", "resource_type", "name", "columns")


# ---------------------------------------------------------------------------
# To dict
# ---------------------------------------------------------------------------


def _plain(value):
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def _leaf_to_dict(obj, names):
    return {n: _plain(getattr(obj, n)) for n in names}


def _node_to_dict(n: Node) -> dict:
    d = {name: _plain(getattr(n, name)) for name in _NODE_SCALAR_FIELDS}
    d["columns"] = [_leaf_to_dict(c, _COLUMN_FIELDS) for c in n.columns]
    d["primary_key"] = (
        None if n.primary_key is None else _leaf_to_dict(n.primary_key, _KEY_FIELDS)
    )
    d["unique_keys"] = [_leaf_to_dict(k, _KEY_FIELDS) for k in n.unique_keys]
    d["foreign_keys"] = [_leaf_to_dict(k, _FK_FIELDS) for k in n.foreign_keys]
    d["checks"] = [_leaf_to_dict(k, _CHECK_FIELDS) for k in n.checks]
    d["indexes"] = [_leaf_to_dict(k, _INDEX_FIELDS) for k in n.indexes]
    d["physical"] = _plain(n.physical)
    d["grants"] = [_leaf_to_dict(k, _GRANT_FIELDS) for k in n.grants]
    d["renamed_from"] = n.renamed_from
    d["original_file_path"] = n.original_file_path
    return d


def manifest_to_dict(m: Manifest) -> dict:
    return {
        "metadata": _plain(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": _plain(m.defaults),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }


# ---------------------------------------------------------------------------
# From dict
# ---------------------------------------------------------------------------


def _leaf_from_dict(cls, names, d):
    return cls(**{n: _plain(d[n]) for n in names if n in d})


def _node_from_dict(d: dict) -> Node:
    kwargs = {n: _plain(d[n]) for n in _NODE_SCALAR_FIELDS + _NODE_TAIL_FIELDS if n in d}
    kwargs["columns"] = [_leaf_from_dict(Column, _COLUMN_FIELDS, c) for c in d["columns"]]
    pk = d.get("primary_key")
    kwargs["primary_key"] = None if pk is None else _leaf_from_dict(KeyConstraint, _KEY_FIELDS, pk)
    kwargs["unique_keys"] = [
        _leaf_from_dict(KeyConstraint, _KEY_FIELDS, k) for k in d.get("unique_keys", [])
    ]
    kwargs["foreign_keys"] = [
        _leaf_from_dict(ForeignKey, _FK_FIELDS, k) for k in d.get("foreign_keys", [])
    ]
    kwargs["checks"] = [_leaf_from_dict(Check, _CHECK_FIELDS, k) for k in d.get("checks", [])]
    kwargs["indexes"] = [_leaf_from_dict(Index, _INDEX_FIELDS, k) for k in d.get("indexes", [])]
    kwargs["grants"] = [_leaf_from_dict(Grant, _GRANT_FIELDS, k) for k in d.get("grants", [])]
    kwargs["renamed_from"] = d.get("renamed_from")
    kwargs["original_file_path"] = d.get("original_file_path")
    return Node(**kwargs)


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata") or {}
    if "dmt_schema_version" not in metadata:
        raise ManifestFormatError("manifest metadata is missing dmt_schema_version")
    version = metadata["dmt_schema_version"]
    if version != 1:
        raise ManifestFormatError(
            "unsupported dmt_schema_version %r (expected 1)" % (version,)
        )
    nodes = {}
    for key, nd in (d.get("nodes") or {}).items():
        for req in _NODE_REQUIRED:
            if req not in nd:
                raise ManifestFormatError(
                    "node %r is missing required key %r" % (key, req)
                )
        nodes[key] = _node_from_dict(nd)
    return Manifest(
        metadata=_plain(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=_plain(d.get("defaults") or {}),
        nodes=nodes,
    )


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def write_manifest(m: Manifest, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as exc:
        raise ManifestFormatError("%s: cannot read manifest: %s" % (path, exc)) from exc
    except ValueError as exc:
        raise ManifestFormatError("%s: invalid JSON: %s" % (path, exc)) from exc
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as exc:
        raise ManifestFormatError("%s: %s" % (path, exc)) from exc


# ---------------------------------------------------------------------------
# Checksums, keys, metadata
# ---------------------------------------------------------------------------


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


def dmt_version() -> str:
    return "0.1.0"


def new_metadata() -> dict:
    return {
        "dmt_schema_version": 1,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }
