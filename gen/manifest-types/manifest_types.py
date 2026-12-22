"""Manifest types: the in-memory shape of a compiled dmt model, its JSON
round trip, artifact metadata, node checksums and relation keys."""

import dataclasses
import functools
import hashlib
import importlib.metadata
import json
import os
import tomllib
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


class ManifestFormatError(ValueError):
    pass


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
    tags: list = field(default_factory=list)
    accepted_values: Optional[list] = None
    meta: dict = field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclass(eq=True)
class ForeignKey:
    name: Optional[str] = None
    columns: list = field(default_factory=list)
    ref_unique_id: Optional[str] = None
    referenced_columns: list = field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass(eq=True)
class Grant:
    privilege: Optional[str] = None
    to: list = field(default_factory=list)


@dataclass(eq=True)
class Index:
    name: Optional[str] = None
    columns: list = field(default_factory=list)
    unique: bool = False


@dataclass(eq=True)
class KeyConstraint:
    name: Optional[str] = None
    columns: list = field(default_factory=list)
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
    tags: list = field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = field(default_factory=dict)
    columns: list = field(default_factory=list)
    primary_key: Optional[KeyConstraint] = None
    unique_keys: list = field(default_factory=list)
    foreign_keys: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    indexes: list = field(default_factory=list)
    physical: dict = field(default_factory=dict)
    grants: list = field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclass(eq=True)
class Manifest:
    metadata: dict = field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = field(default_factory=dict)
    nodes: dict = field(default_factory=dict)
    api: Optional[dict] = None


_REQUIRED_NODE_KEYS = ("unique_id", "resource_type", "name", "columns")


def _plain(v):
    """Recursively copy a value into plain JSON types."""
    if dataclasses.is_dataclass(v):
        return {f.name: _plain(getattr(v, f.name)) for f in dataclasses.fields(v)}
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def _node_to_dict(n: Node) -> dict:
    return _plain(n)


def manifest_to_dict(m: Manifest) -> dict:
    d = {
        "metadata": _plain(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": _plain(m.defaults),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }
    if m.api is not None:
        d["api"] = _plain(m.api)
    return d


def _build(cls, d: dict):
    return cls(**{f.name: d[f.name] for f in dataclasses.fields(cls) if f.name in d})


def _node_from_dict(d: dict) -> Node:
    for key in _REQUIRED_NODE_KEYS:
        if key not in d:
            raise ManifestFormatError(
                f"node {d.get('unique_id')!r} lacks required key {key!r}"
            )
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
    metadata = d.get("metadata") or {}
    version = metadata.get("dmt_schema_version")
    if version != 1:
        raise ManifestFormatError(f"unsupported dmt_schema_version: {version!r}")
    return Manifest(
        metadata=metadata,
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=d.get("defaults") or {},
        nodes={uid: _node_from_dict(nd) for uid, nd in (d.get("nodes") or {}).items()},
        api=d.get("api"),
    )


def write_manifest(m: Manifest, path: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    with open(path, "wb") as f:
        f.write(text.encode("utf-8"))


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise ManifestFormatError(f"{path}: cannot read manifest: {e}") from e
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError as e:
        raise ManifestFormatError(f"{path}: invalid JSON: {e}") from e
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as e:
        raise ManifestFormatError(f"{path}: {e}") from e


def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    d.pop("original_file_path", None)
    canonical = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = f"{n.schema}.{n.name}".lower()
    if n.database is not None:
        key = f"{n.database}.".lower() + key
    return key


def _source_root() -> Optional[Path]:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            return parent.parent
    return None


@functools.lru_cache(maxsize=None)
def dmt_version() -> str:
    root = _source_root()
    if root is not None:
        pyproject = root / "pyproject.toml"
        if pyproject.is_file():
            with open(pyproject, "rb") as f:
                project = tomllib.load(f).get("project", {})
            if project.get("name") == "biform-dmt":
                return project["version"]
    try:
        return importlib.metadata.version("biform-dmt")
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


def new_metadata() -> dict:
    return {
        "dmt_schema_version": 1,
        "dmt_version": dmt_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invocation_id": str(uuid.uuid4()),
    }
