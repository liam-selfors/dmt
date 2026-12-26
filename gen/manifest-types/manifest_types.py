"""Manifest types: in-memory compiled model, its JSON form, metadata and checksums."""

from __future__ import annotations

import functools
import hashlib
import importlib.metadata
import json
import tomllib
import uuid
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path

__all__ = [
    "Check",
    "Column",
    "ForeignKey",
    "Grant",
    "Index",
    "KeyConstraint",
    "Manifest",
    "ManifestFormatError",
    "Node",
    "dmt_version",
    "manifest_from_dict",
    "manifest_to_dict",
    "new_metadata",
    "node_checksum",
    "read_manifest",
    "relation_key",
    "write_manifest",
]


class ManifestFormatError(ValueError):
    """A manifest document or file is not in the expected format."""


@dataclass(eq=True)
class Check:
    name: str | None = None
    expression: str | None = None
    enforcement: str = "auto"


@dataclass(eq=True)
class Column:
    name: str | None = None
    type: str | None = None
    nullable: bool = True
    default: object = None
    identity: bool = False
    description: str = ""
    classification: str | None = None
    tags: list = field(default_factory=list)
    accepted_values: list | None = None
    meta: dict = field(default_factory=dict)
    renamed_from: str | None = None
    default_sql: bool = False
    default_printed: str | None = None


@dataclass(eq=True)
class ForeignKey:
    name: str | None = None
    columns: list = field(default_factory=list)
    ref_unique_id: str | None = None
    referenced_columns: list = field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass(eq=True)
class Grant:
    privilege: str | None = None
    to: list = field(default_factory=list)


@dataclass(eq=True)
class Index:
    name: str | None = None
    columns: list = field(default_factory=list)
    unique: bool = False
    postgres: dict | None = None


@dataclass(eq=True)
class KeyConstraint:
    name: str | None = None
    columns: list = field(default_factory=list)
    enforcement: str = "auto"


@dataclass(eq=True)
class Node:
    unique_id: str | None = None
    resource_type: str | None = None
    package: str | None = None
    name: str | None = None
    database: str | None = None
    schema: str | None = None
    source_name: str | None = None
    description: str = ""
    subject_area: str | None = None
    tags: list = field(default_factory=list)
    owner: str | None = None
    meta: dict = field(default_factory=dict)
    columns: list = field(default_factory=list)
    primary_key: KeyConstraint | None = None
    unique_keys: list = field(default_factory=list)
    foreign_keys: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    indexes: list = field(default_factory=list)
    physical: dict = field(default_factory=dict)
    grants: list = field(default_factory=list)
    renamed_from: str | None = None
    original_file_path: str | None = None


@dataclass(eq=True)
class Manifest:
    metadata: dict = field(default_factory=dict)
    project_name: str | None = None
    target_name: str | None = None
    adapter_type: str | None = None
    defaults: dict = field(default_factory=dict)
    nodes: dict = field(default_factory=dict)
    api: dict | None = None
    platform: dict | None = None


def _names(cls) -> tuple:
    return tuple(f.name for f in fields(cls))


_CHECK_FIELDS = _names(Check)
_FK_FIELDS = _names(ForeignKey)
_GRANT_FIELDS = _names(Grant)
_KEY_FIELDS = _names(KeyConstraint)
_COLUMN_BASE_FIELDS = tuple(
    n for n in _names(Column) if n not in ("default_sql", "default_printed")
)
_COLUMN_FIELDS = _names(Column)
_INDEX_BASE_FIELDS = ("name", "columns", "unique")
_INDEX_FIELDS = _names(Index)
_NODE_FIELDS = _names(Node)
_NODE_REQUIRED = ("unique_id", "resource_type", "name", "columns")


def _copy(v):
    if isinstance(v, dict):
        return {k: _copy(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_copy(x) for x in v]
    return v


def _simple_to_dict(obj, names: tuple) -> dict:
    return {n: _copy(getattr(obj, n)) for n in names}


def _simple_from_dict(cls, d: dict, names: tuple):
    return cls(**{n: _copy(d[n]) for n in names if n in d})


def _column_to_dict(c: Column) -> dict:
    out = _simple_to_dict(c, _COLUMN_BASE_FIELDS)
    if c.default_sql:
        out["default_sql"] = True
    if c.default_printed is not None:
        out["default_printed"] = c.default_printed
    return out


def _index_to_dict(ix: Index) -> dict:
    out = _simple_to_dict(ix, _INDEX_BASE_FIELDS)
    if ix.postgres is not None:
        out["postgres"] = _copy(ix.postgres)
    return out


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
        "tags": _copy(n.tags),
        "owner": n.owner,
        "meta": _copy(n.meta),
        "columns": [_column_to_dict(c) for c in n.columns],
        "primary_key": None
        if n.primary_key is None
        else _simple_to_dict(n.primary_key, _KEY_FIELDS),
        "unique_keys": [_simple_to_dict(k, _KEY_FIELDS) for k in n.unique_keys],
        "foreign_keys": [_simple_to_dict(k, _FK_FIELDS) for k in n.foreign_keys],
        "checks": [_simple_to_dict(k, _CHECK_FIELDS) for k in n.checks],
        "indexes": [_index_to_dict(ix) for ix in n.indexes],
        "physical": _copy(n.physical),
        "grants": [_simple_to_dict(g, _GRANT_FIELDS) for g in n.grants],
        "renamed_from": n.renamed_from,
        "original_file_path": n.original_file_path,
    }


def _node_from_dict(key, d: dict) -> Node:
    for req in _NODE_REQUIRED:
        if req not in d:
            raise ManifestFormatError(f"node {key!r} lacks required key {req!r}")
    kwargs = {}
    for n in _NODE_FIELDS:
        if n not in d:
            continue
        v = d[n]
        if n == "columns":
            v = [_simple_from_dict(Column, c, _COLUMN_FIELDS) for c in v]
        elif n == "primary_key":
            v = None if v is None else _simple_from_dict(KeyConstraint, v, _KEY_FIELDS)
        elif n == "unique_keys":
            v = [_simple_from_dict(KeyConstraint, k, _KEY_FIELDS) for k in v]
        elif n == "foreign_keys":
            v = [_simple_from_dict(ForeignKey, k, _FK_FIELDS) for k in v]
        elif n == "checks":
            v = [_simple_from_dict(Check, k, _CHECK_FIELDS) for k in v]
        elif n == "indexes":
            v = [_simple_from_dict(Index, k, _INDEX_FIELDS) for k in v]
        elif n == "grants":
            v = [_simple_from_dict(Grant, k, _GRANT_FIELDS) for k in v]
        else:
            v = _copy(v)
        kwargs[n] = v
    return Node(**kwargs)


def manifest_to_dict(m: Manifest) -> dict:
    out = {
        "metadata": _copy(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": _copy(m.defaults),
        "nodes": {k: _node_to_dict(m.nodes[k]) for k in sorted(m.nodes)},
    }
    if m.api is not None:
        out["api"] = _copy(m.api)
    if m.platform is not None:
        out["platform"] = _copy(m.platform)
    return out


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata") or {}
    version = metadata.get("dmt_schema_version")
    if version != 1:
        raise ManifestFormatError(
            f"unsupported dmt_schema_version {version!r} (expected 1)"
        )
    nodes = {k: _node_from_dict(k, v) for k, v in (d.get("nodes") or {}).items()}
    return Manifest(
        metadata=_copy(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=_copy(d.get("defaults") or {}),
        nodes=nodes,
        api=_copy(d.get("api")),
        platform=_copy(d.get("platform")),
    )


def write_manifest(m: Manifest, path: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    p.write_bytes(text.encode("utf-8"))


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as e:
        raise ManifestFormatError(f"{path}: cannot read manifest: {e}") from e
    except json.JSONDecodeError as e:
        raise ManifestFormatError(f"{path}: invalid JSON: {e}") from e
    try:
        return manifest_from_dict(data)
    except ManifestFormatError as e:
        raise ManifestFormatError(f"{path}: {e}") from e


def node_checksum(n: Node) -> str:
    d = _node_to_dict(n)
    del d["original_file_path"]
    canon = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canon.encode("utf-8")).hexdigest()


def relation_key(n: Node) -> str:
    key = f"{n.schema}.{n.name}"
    if n.database is not None:
        key = f"{n.database}.{key}"
    return key.lower()


def _source_root() -> Path | None:
    for parent in Path(__file__).resolve().parents:
        if parent.name == "gen":
            return parent.parent
    return None


@functools.lru_cache(maxsize=None)
def dmt_version() -> str:
    root = _source_root()
    if root is not None:
        pyproject = root / "pyproject.toml"
        if pyproject.is_file():
            with open(pyproject, "rb") as fh:
                project = tomllib.load(fh).get("project", {})
            if project.get("name") == "biform-dmt":
                return str(project["version"])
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
