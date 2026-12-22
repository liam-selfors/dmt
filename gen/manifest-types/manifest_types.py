"""Manifest types: in-memory model shapes, JSON round trip, metadata, checksums."""

import datetime
import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field, fields


class ManifestFormatError(ValueError):
    pass


@dataclass(eq=True)
class Check:
    name: object = None
    expression: object = None
    enforcement: object = "auto"


@dataclass(eq=True)
class Column:
    name: object = None
    type: object = None
    nullable: object = True
    default: object = None
    identity: object = False
    description: object = ""
    classification: object = None
    tags: list = field(default_factory=list)
    accepted_values: object = None
    meta: dict = field(default_factory=dict)
    renamed_from: object = None


@dataclass(eq=True)
class ForeignKey:
    name: object = None
    columns: list = field(default_factory=list)
    ref_unique_id: object = None
    referenced_columns: list = field(default_factory=list)
    on_delete: object = "no_action"
    on_update: object = "no_action"
    cardinality: object = "many_to_one"
    optional: object = False
    enforcement: object = "auto"


@dataclass(eq=True)
class Grant:
    privilege: object = None
    to: list = field(default_factory=list)


@dataclass(eq=True)
class Index:
    name: object = None
    columns: list = field(default_factory=list)
    unique: object = False


@dataclass(eq=True)
class KeyConstraint:
    name: object = None
    columns: list = field(default_factory=list)
    enforcement: object = "auto"


@dataclass(eq=True)
class Node:
    unique_id: object = None
    resource_type: object = None
    package: object = None
    name: object = None
    database: object = None
    schema: object = None
    source_name: object = None
    description: object = ""
    subject_area: object = None
    tags: list = field(default_factory=list)
    owner: object = None
    meta: dict = field(default_factory=dict)
    columns: list = field(default_factory=list)
    primary_key: object = None
    unique_keys: list = field(default_factory=list)
    foreign_keys: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    indexes: list = field(default_factory=list)
    physical: dict = field(default_factory=dict)
    grants: list = field(default_factory=list)
    renamed_from: object = None
    original_file_path: object = None


@dataclass(eq=True)
class Manifest:
    metadata: dict = field(default_factory=dict)
    project_name: object = None
    target_name: object = None
    adapter_type: object = None
    defaults: dict = field(default_factory=dict)
    nodes: dict = field(default_factory=dict)
    api: object = None


_FIELDS = {
    cls: tuple(f.name for f in fields(cls))
    for cls in (Check, Column, ForeignKey, Grant, Index, KeyConstraint, Node)
}

_REQUIRED_NODE_KEYS = ("unique_id", "resource_type", "name", "columns")


def _plain(v):
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    names = _FIELDS.get(type(v))
    if names is not None:
        return {name: _plain(getattr(v, name)) for name in names}
    return v


def _build(cls, d):
    return cls(**{k: d[k] for k in _FIELDS[cls] if k in d})


def _node_from_dict(d):
    for key in _REQUIRED_NODE_KEYS:
        if key not in d:
            raise ManifestFormatError(
                f"node {d.get('unique_id')!r} lacks required key {key!r}"
            )
    node = _build(Node, d)
    node.columns = [_build(Column, c) for c in node.columns]
    if node.primary_key is not None:
        node.primary_key = _build(KeyConstraint, node.primary_key)
    node.unique_keys = [_build(KeyConstraint, k) for k in node.unique_keys]
    node.foreign_keys = [_build(ForeignKey, k) for k in node.foreign_keys]
    node.checks = [_build(Check, c) for c in node.checks]
    node.indexes = [_build(Index, i) for i in node.indexes]
    node.grants = [_build(Grant, g) for g in node.grants]
    return node


def manifest_to_dict(m):
    d = {
        "metadata": _plain(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": _plain(m.defaults),
        "nodes": {k: _plain(m.nodes[k]) for k in sorted(m.nodes)},
    }
    if m.api is not None:
        d["api"] = _plain(m.api)
    return d


def manifest_from_dict(d):
    metadata = d.get("metadata") or {}
    version = metadata.get("dmt_schema_version")
    if version != 1:
        raise ManifestFormatError(
            f"unsupported dmt_schema_version: {version!r} (expected 1)"
        )
    return Manifest(
        metadata=dict(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=dict(d.get("defaults") or {}),
        nodes={k: _node_from_dict(v) for k, v in (d.get("nodes") or {}).items()},
        api=d.get("api"),
    )


def write_manifest(m, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_manifest(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ManifestFormatError(f"{path}: cannot read manifest: {exc}") from exc
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as exc:
        raise ManifestFormatError(f"{path}: {exc}") from exc


def node_checksum(n):
    d = _plain(n)
    d.pop("original_file_path", None)
    canonical = json.dumps(
        d, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def relation_key(n):
    key = f"{n.schema}.{n.name}".lower()
    if n.database is not None:
        key = f"{n.database}".lower() + "." + key
    return key


def dmt_version():
    return "0.1.0a7"


def new_metadata():
    now = datetime.datetime.now(datetime.timezone.utc)
    return {
        "dmt_schema_version": 1,
        "dmt_version": dmt_version(),
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }
