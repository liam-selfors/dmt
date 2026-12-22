"""In-memory manifest shapes, their JSON form, artifact metadata and node checksums."""

import dataclasses
import datetime
import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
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

_DMT_VERSION = "0.1.0a6"
_SCHEMA_VERSION = 1


class ManifestFormatError(ValueError):
    """A manifest document or file does not have the expected format."""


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


# Fields holding nested dataclasses, handled specially when converting.
_NODE_LIST_FIELDS = {
    "columns": Column,
    "unique_keys": KeyConstraint,
    "foreign_keys": ForeignKey,
    "checks": Check,
    "indexes": Index,
    "grants": Grant,
}
_NODE_REQUIRED = ("unique_id", "resource_type", "name", "columns")


def _canon(value):
    """Copy a free-form JSON value, sorting dict keys so output is deterministic."""
    if isinstance(value, dict):
        return {k: _canon(value[k]) for k in sorted(value)}
    if isinstance(value, list):
        return [_canon(v) for v in value]
    return value


def _simple_to_dict(obj) -> dict:
    return {f.name: _canon(getattr(obj, f.name)) for f in dataclasses.fields(obj)}


def _simple_from_dict(cls, d: dict):
    return cls(**{f.name: d[f.name] for f in dataclasses.fields(cls) if f.name in d})


def _node_to_dict(n: Node) -> dict:
    out = {}
    for f in dataclasses.fields(Node):
        value = getattr(n, f.name)
        if f.name in _NODE_LIST_FIELDS:
            out[f.name] = [_simple_to_dict(item) for item in value]
        elif f.name == "primary_key":
            out[f.name] = None if value is None else _simple_to_dict(value)
        else:
            out[f.name] = _canon(value)
    return out


def _node_from_dict(key, d: dict) -> Node:
    for required in _NODE_REQUIRED:
        if required not in d:
            raise ManifestFormatError(f"node {key!r} lacks required key {required!r}")
    kwargs = {}
    for f in dataclasses.fields(Node):
        if f.name not in d:
            continue
        value = d[f.name]
        if f.name in _NODE_LIST_FIELDS:
            cls = _NODE_LIST_FIELDS[f.name]
            kwargs[f.name] = [_simple_from_dict(cls, item) for item in value]
        elif f.name == "primary_key":
            kwargs[f.name] = None if value is None else _simple_from_dict(KeyConstraint, value)
        else:
            kwargs[f.name] = value
    return Node(**kwargs)


def manifest_to_dict(m: Manifest) -> dict:
    return {
        "metadata": dict(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": _canon(m.defaults),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata")
    version = metadata.get("dmt_schema_version") if isinstance(metadata, dict) else None
    if version != _SCHEMA_VERSION:
        raise ManifestFormatError(
            f"unsupported dmt_schema_version {version!r}; expected {_SCHEMA_VERSION}"
        )
    nodes = {key: _node_from_dict(key, value) for key, value in d.get("nodes", {}).items()}
    return Manifest(
        metadata=dict(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=dict(d.get("defaults", {})),
        nodes=nodes,
    )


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


def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    del d["original_file_path"]
    canonical = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = f"{n.schema}.{n.name}".lower()
    if n.database:
        key = f"{n.database}".lower() + "." + key
    return key


def new_metadata() -> dict:
    now = datetime.datetime.now(datetime.timezone.utc)
    return {
        "dmt_schema_version": _SCHEMA_VERSION,
        "dmt_version": dmt_version(),
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }


def dmt_version() -> str:
    return _DMT_VERSION
