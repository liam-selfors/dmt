"""Manifest types: the in-memory shape of a compiled dmt model, its JSON form,
artifact metadata, manifest file I/O, node checksums and relation keys."""

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

_DMT_VERSION = "0.1.0a3"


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


_FIELD_NAMES = {
    cls: tuple(f.name for f in fields(cls))
    for cls in (Check, Column, ForeignKey, Grant, Index, KeyConstraint, Node, Manifest)
}

_REQUIRED_NODE_KEYS = ("unique_id", "resource_type", "name", "columns")


# ---------------------------------------------------------------- to dict

def _column_to_dict(c: Column) -> dict:
    return {
        "name": c.name,
        "type": c.type,
        "nullable": c.nullable,
        "default": c.default,
        "identity": c.identity,
        "description": c.description,
        "classification": c.classification,
        "tags": list(c.tags),
        "accepted_values": None if c.accepted_values is None else list(c.accepted_values),
        "meta": dict(c.meta),
        "renamed_from": c.renamed_from,
    }


def _key_to_dict(k: KeyConstraint) -> dict:
    return {"name": k.name, "columns": list(k.columns), "enforcement": k.enforcement}


def _fk_to_dict(f: ForeignKey) -> dict:
    return {
        "name": f.name,
        "columns": list(f.columns),
        "ref_unique_id": f.ref_unique_id,
        "referenced_columns": list(f.referenced_columns),
        "on_delete": f.on_delete,
        "on_update": f.on_update,
        "cardinality": f.cardinality,
        "optional": f.optional,
        "enforcement": f.enforcement,
    }


def _check_to_dict(c: Check) -> dict:
    return {"name": c.name, "expression": c.expression, "enforcement": c.enforcement}


def _index_to_dict(i: Index) -> dict:
    return {"name": i.name, "columns": list(i.columns), "unique": i.unique}


def _grant_to_dict(g: Grant) -> dict:
    return {"privilege": g.privilege, "to": list(g.to)}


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
        "meta": dict(n.meta),
        "columns": [_column_to_dict(c) for c in n.columns],
        "primary_key": None if n.primary_key is None else _key_to_dict(n.primary_key),
        "unique_keys": [_key_to_dict(k) for k in n.unique_keys],
        "foreign_keys": [_fk_to_dict(f) for f in n.foreign_keys],
        "checks": [_check_to_dict(c) for c in n.checks],
        "indexes": [_index_to_dict(i) for i in n.indexes],
        "physical": dict(n.physical),
        "grants": [_grant_to_dict(g) for g in n.grants],
        "renamed_from": n.renamed_from,
        "original_file_path": n.original_file_path,
    }


def manifest_to_dict(m: Manifest) -> dict:
    return {
        "metadata": dict(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": dict(m.defaults),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }


# -------------------------------------------------------------- from dict

def _build(cls, data: dict):
    return cls(**{k: data[k] for k in _FIELD_NAMES[cls] if k in data})


def _node_from_dict(d: dict) -> Node:
    for key in _REQUIRED_NODE_KEYS:
        if key not in d:
            raise ManifestFormatError(
                f"node {d.get('unique_id')!r} is missing required key {key!r}"
            )
    node = _build(Node, d)
    node.columns = [_build(Column, c) for c in node.columns]
    node.primary_key = None if node.primary_key is None else _build(KeyConstraint, node.primary_key)
    node.unique_keys = [_build(KeyConstraint, k) for k in node.unique_keys]
    node.foreign_keys = [_build(ForeignKey, f) for f in node.foreign_keys]
    node.checks = [_build(Check, c) for c in node.checks]
    node.indexes = [_build(Index, i) for i in node.indexes]
    node.grants = [_build(Grant, g) for g in node.grants]
    return node


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata", {})
    version = metadata.get("dmt_schema_version")
    if version != 1:
        raise ManifestFormatError(f"unsupported dmt_schema_version: {version!r}")
    return Manifest(
        metadata=dict(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=dict(d.get("defaults", {})),
        nodes={uid: _node_from_dict(nd) for uid, nd in d.get("nodes", {}).items()},
    )


# ------------------------------------------------------------------- files

def write_manifest(m: Manifest, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ManifestFormatError(f"cannot read manifest {path}: {exc}") from exc
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as exc:
        raise ManifestFormatError(f"{path}: {exc}") from exc


# ------------------------------------------------------------------ helpers

def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    del d["original_file_path"]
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
    return {
        "dmt_schema_version": 1,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }
