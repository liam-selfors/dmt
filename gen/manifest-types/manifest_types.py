"""In-memory manifest types, their JSON form, artifact metadata and node checksums."""

from __future__ import annotations

import functools
import hashlib
import importlib.metadata
import json
import os
import uuid
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:  # Python 3.11+
    import tomllib as _toml
except ModuleNotFoundError:  # pragma: no cover
    _toml = None


class ManifestFormatError(ValueError):
    """Raised when a manifest document or file cannot be read."""


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class Check:
    name: Optional[str] = None
    expression: Optional[str] = None
    enforcement: str = "auto"


@dataclass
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
    default_sql: bool = False


@dataclass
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


@dataclass
class Grant:
    privilege: Optional[str] = None
    to: List[str] = field(default_factory=list)


@dataclass
class Index:
    name: Optional[str] = None
    columns: List[str] = field(default_factory=list)
    unique: bool = False


@dataclass
class KeyConstraint:
    name: Optional[str] = None
    columns: List[str] = field(default_factory=list)
    enforcement: str = "auto"


@dataclass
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


@dataclass
class Manifest:
    metadata: Dict[str, Any] = field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: Dict[str, Any] = field(default_factory=dict)
    nodes: Dict[str, Node] = field(default_factory=dict)
    api: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------------------
# To dict
# ---------------------------------------------------------------------------


def _check_to_dict(c: Check) -> dict:
    return {"name": c.name, "expression": c.expression, "enforcement": c.enforcement}


def _column_to_dict(c: Column) -> dict:
    d = {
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
    if c.default_sql:
        d["default_sql"] = True
    return d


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


def _grant_to_dict(g: Grant) -> dict:
    return {"privilege": g.privilege, "to": list(g.to)}


def _index_to_dict(i: Index) -> dict:
    return {"name": i.name, "columns": list(i.columns), "unique": i.unique}


def _key_to_dict(k: KeyConstraint) -> dict:
    return {"name": k.name, "columns": list(k.columns), "enforcement": k.enforcement}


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
    d = {
        "metadata": dict(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": dict(m.defaults),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }
    if m.api is not None:
        d["api"] = m.api
    return d


# ---------------------------------------------------------------------------
# From dict
# ---------------------------------------------------------------------------


def _build(cls, d: dict):
    return cls(**{f.name: d[f.name] for f in fields(cls) if f.name in d})


_NODE_REQUIRED = ("unique_id", "resource_type", "name", "columns")


def _node_from_dict(d: dict) -> Node:
    for key in _NODE_REQUIRED:
        if key not in d:
            raise ManifestFormatError(
                f"node {d.get('unique_id')!r} lacks required key {key!r}"
            )
    n = _build(Node, d)
    n.columns = [_build(Column, c) for c in n.columns]
    if n.primary_key is not None:
        n.primary_key = _build(KeyConstraint, n.primary_key)
    n.unique_keys = [_build(KeyConstraint, k) for k in n.unique_keys]
    n.foreign_keys = [_build(ForeignKey, f) for f in n.foreign_keys]
    n.checks = [_build(Check, c) for c in n.checks]
    n.indexes = [_build(Index, i) for i in n.indexes]
    n.grants = [_build(Grant, g) for g in n.grants]
    return n


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata") or {}
    version = metadata.get("dmt_schema_version")
    if version != 1:
        raise ManifestFormatError(
            f"unsupported dmt_schema_version {version!r} (expected 1)"
        )
    nodes = {uid: _node_from_dict(nd) for uid, nd in (d.get("nodes") or {}).items()}
    return Manifest(
        metadata=dict(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=dict(d.get("defaults") or {}),
        nodes=nodes,
        api=d.get("api"),
    )


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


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
        raise ManifestFormatError(f"{path}: cannot read manifest: {exc}") from exc
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as exc:
        raise ManifestFormatError(f"{path}: {exc}") from exc


# ---------------------------------------------------------------------------
# Checksums and keys
# ---------------------------------------------------------------------------


def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    del d["original_file_path"]
    text = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = f"{n.schema}.{n.name}".lower()
    if n.database:
        key = f"{n.database}.".lower() + key
    return key


# ---------------------------------------------------------------------------
# Metadata and version
# ---------------------------------------------------------------------------

_DIST_NAME = "biform-dmt"


def _source_root() -> Optional[Path]:
    for parent in Path(__file__).resolve().parents:
        if parent.name == "gen":
            return parent.parent
    return None


def _pyproject_version() -> Optional[str]:
    root = _source_root()
    if root is None:
        return None
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return None
    with open(pyproject, "rb") as fh:
        data = _toml.load(fh)
    project = data.get("project") or {}
    if project.get("name") == _DIST_NAME:
        return project.get("version")
    return None


@functools.lru_cache(maxsize=None)
def dmt_version() -> str:
    version = _pyproject_version()
    if version:
        return version
    try:
        return importlib.metadata.version(_DIST_NAME)
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


def new_metadata() -> dict:
    return {
        "dmt_schema_version": 1,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }
