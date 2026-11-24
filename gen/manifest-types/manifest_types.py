"""Manifest types: in-memory shape of a compiled model, its JSON form,
artifact metadata, node checksums and relation keys."""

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

_DMT_VERSION = "0.1.0"
_SCHEMA_VERSION = 1

_METADATA_ORDER = ("dmt_schema_version", "dmt_version", "generated_at", "invocation_id")
_DEFAULTS_ORDER = ("enforcement", "strict_constraints")
_NODE_REQUIRED = ("unique_id", "resource_type", "name", "columns")


class ManifestFormatError(ValueError):
    """Raised when a manifest document cannot be read."""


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


# ---------------------------------------------------------------------------
# Plain-value helpers
# ---------------------------------------------------------------------------


def _plain(value):
    """Copy a free-form value into plain JSON types with sorted dict keys."""
    if isinstance(value, dict):
        return {str(k): _plain(value[k]) for k in sorted(value, key=str)}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _ordered(d, order):
    """Known keys first in document order, then remaining keys sorted."""
    out = {k: _plain(d[k]) for k in order if k in d}
    for k in sorted((k for k in d if k not in out), key=str):
        out[str(k)] = _plain(d[k])
    return out


def _simple_to_dict(obj):
    return {f.name: _plain(getattr(obj, f.name)) for f in dataclasses.fields(obj)}


def _simple_from_dict(cls, d):
    return cls(**{f.name: _plain(d[f.name]) for f in dataclasses.fields(cls) if f.name in d})


# ---------------------------------------------------------------------------
# Node conversion
# ---------------------------------------------------------------------------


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
        "tags": _plain(n.tags),
        "owner": n.owner,
        "meta": _plain(n.meta),
        "columns": [_simple_to_dict(c) for c in n.columns],
        "primary_key": None if n.primary_key is None else _simple_to_dict(n.primary_key),
        "unique_keys": [_simple_to_dict(k) for k in n.unique_keys],
        "foreign_keys": [_simple_to_dict(k) for k in n.foreign_keys],
        "checks": [_simple_to_dict(c) for c in n.checks],
        "indexes": [_simple_to_dict(i) for i in n.indexes],
        "physical": _plain(n.physical),
        "grants": [_simple_to_dict(g) for g in n.grants],
        "renamed_from": n.renamed_from,
        "original_file_path": n.original_file_path,
    }


def _node_from_dict(d: dict) -> Node:
    for key in _NODE_REQUIRED:
        if key not in d:
            raise ManifestFormatError(
                "node %r lacks required key %r" % (d.get("unique_id"), key)
            )
    kwargs = {}
    for f in dataclasses.fields(Node):
        if f.name not in d:
            continue
        v = d[f.name]
        if f.name == "columns":
            v = [_simple_from_dict(Column, c) for c in v]
        elif f.name == "primary_key":
            v = None if v is None else _simple_from_dict(KeyConstraint, v)
        elif f.name == "unique_keys":
            v = [_simple_from_dict(KeyConstraint, k) for k in v]
        elif f.name == "foreign_keys":
            v = [_simple_from_dict(ForeignKey, k) for k in v]
        elif f.name == "checks":
            v = [_simple_from_dict(Check, c) for c in v]
        elif f.name == "indexes":
            v = [_simple_from_dict(Index, i) for i in v]
        elif f.name == "grants":
            v = [_simple_from_dict(Grant, g) for g in v]
        else:
            v = _plain(v)
        kwargs[f.name] = v
    return Node(**kwargs)


# ---------------------------------------------------------------------------
# Manifest conversion
# ---------------------------------------------------------------------------


def manifest_to_dict(m: Manifest) -> dict:
    return {
        "metadata": _ordered(m.metadata, _METADATA_ORDER),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": _ordered(m.defaults, _DEFAULTS_ORDER),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata", {})
    version = metadata.get("dmt_schema_version")
    if version != _SCHEMA_VERSION:
        raise ManifestFormatError(
            "unsupported or missing metadata.dmt_schema_version: %r" % (version,)
        )
    nodes = {}
    for uid, nd in d.get("nodes", {}).items():
        nodes[uid] = _node_from_dict(nd)
    return Manifest(
        metadata=_plain(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=_plain(d.get("defaults", {})),
        nodes=nodes,
    )


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def write_manifest(m: Manifest, path: str) -> None:
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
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
    d.pop("original_file_path")
    canonical = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = ("%s.%s" % (n.schema, n.name)).lower()
    if n.database:
        key = "%s.%s" % (n.database.lower(), key)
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
