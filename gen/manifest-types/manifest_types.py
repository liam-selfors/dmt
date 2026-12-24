"""In-memory shape of a compiled dmt model, its JSON form, artifact metadata,
node checksums and relation keys."""

import copy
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
from typing import Any


class ManifestFormatError(ValueError):
    """Raised when a manifest document or file cannot be read."""


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class Check:
    name: str | None = None
    expression: str | None = None
    enforcement: str = "auto"


@dataclass
class Column:
    name: str | None = None
    type: str | None = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: str | None = None
    tags: list = field(default_factory=list)
    accepted_values: list | None = None
    meta: dict = field(default_factory=dict)
    renamed_from: str | None = None
    default_sql: bool = False
    default_printed: str | None = None


@dataclass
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


@dataclass
class Grant:
    privilege: str | None = None
    to: list = field(default_factory=list)


@dataclass
class Index:
    name: str | None = None
    columns: list = field(default_factory=list)
    unique: bool = False


@dataclass
class KeyConstraint:
    name: str | None = None
    columns: list = field(default_factory=list)
    enforcement: str = "auto"


@dataclass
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


@dataclass
class Manifest:
    metadata: dict = field(default_factory=dict)
    project_name: str | None = None
    target_name: str | None = None
    adapter_type: str | None = None
    defaults: dict = field(default_factory=dict)
    nodes: dict = field(default_factory=dict)
    api: dict | None = None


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
        "default": copy.deepcopy(c.default),
        "identity": c.identity,
        "description": c.description,
        "classification": c.classification,
        "tags": list(c.tags),
        "accepted_values": copy.deepcopy(c.accepted_values),
        "meta": copy.deepcopy(c.meta),
        "renamed_from": c.renamed_from,
    }
    if c.default_sql:
        d["default_sql"] = True
    if c.default_printed is not None:
        d["default_printed"] = c.default_printed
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
        "meta": copy.deepcopy(n.meta),
        "columns": [_column_to_dict(c) for c in n.columns],
        "primary_key": None if n.primary_key is None else _key_to_dict(n.primary_key),
        "unique_keys": [_key_to_dict(k) for k in n.unique_keys],
        "foreign_keys": [_fk_to_dict(f) for f in n.foreign_keys],
        "checks": [_check_to_dict(c) for c in n.checks],
        "indexes": [_index_to_dict(i) for i in n.indexes],
        "physical": copy.deepcopy(n.physical),
        "grants": [_grant_to_dict(g) for g in n.grants],
        "renamed_from": n.renamed_from,
        "original_file_path": n.original_file_path,
    }


def manifest_to_dict(m: Manifest) -> dict:
    d = {
        "metadata": copy.deepcopy(m.metadata),
        "project_name": m.project_name,
        "target_name": m.target_name,
        "adapter_type": m.adapter_type,
        "defaults": copy.deepcopy(m.defaults),
        "nodes": {uid: _node_to_dict(m.nodes[uid]) for uid in sorted(m.nodes)},
    }
    if m.api is not None:
        d["api"] = copy.deepcopy(m.api)
    return d


# ---------------------------------------------------------------------------
# From dict
# ---------------------------------------------------------------------------


def _check_from_dict(d: dict) -> Check:
    return Check(
        name=d.get("name"),
        expression=d.get("expression"),
        enforcement=d.get("enforcement", "auto"),
    )


def _column_from_dict(d: dict) -> Column:
    return Column(
        name=d.get("name"),
        type=d.get("type"),
        nullable=d.get("nullable", True),
        default=copy.deepcopy(d.get("default")),
        identity=d.get("identity", False),
        description=d.get("description", ""),
        classification=d.get("classification"),
        tags=list(d.get("tags", [])),
        accepted_values=copy.deepcopy(d.get("accepted_values")),
        meta=copy.deepcopy(d.get("meta", {})),
        renamed_from=d.get("renamed_from"),
        default_sql=d.get("default_sql", False),
        default_printed=d.get("default_printed"),
    )


def _fk_from_dict(d: dict) -> ForeignKey:
    return ForeignKey(
        name=d.get("name"),
        columns=list(d.get("columns", [])),
        ref_unique_id=d.get("ref_unique_id"),
        referenced_columns=list(d.get("referenced_columns", [])),
        on_delete=d.get("on_delete", "no_action"),
        on_update=d.get("on_update", "no_action"),
        cardinality=d.get("cardinality", "many_to_one"),
        optional=d.get("optional", False),
        enforcement=d.get("enforcement", "auto"),
    )


def _grant_from_dict(d: dict) -> Grant:
    return Grant(privilege=d.get("privilege"), to=list(d.get("to", [])))


def _index_from_dict(d: dict) -> Index:
    return Index(
        name=d.get("name"),
        columns=list(d.get("columns", [])),
        unique=d.get("unique", False),
    )


def _key_from_dict(d: dict) -> KeyConstraint:
    return KeyConstraint(
        name=d.get("name"),
        columns=list(d.get("columns", [])),
        enforcement=d.get("enforcement", "auto"),
    )


_REQUIRED_NODE_KEYS = ("unique_id", "resource_type", "name", "columns")


def _node_from_dict(key: str, d: dict) -> Node:
    for k in _REQUIRED_NODE_KEYS:
        if k not in d:
            raise ManifestFormatError(f"node {key!r} lacks required key {k!r}")
    pk = d.get("primary_key")
    return Node(
        unique_id=d["unique_id"],
        resource_type=d["resource_type"],
        package=d.get("package"),
        name=d["name"],
        database=d.get("database"),
        schema=d.get("schema"),
        source_name=d.get("source_name"),
        description=d.get("description", ""),
        subject_area=d.get("subject_area"),
        tags=list(d.get("tags", [])),
        owner=d.get("owner"),
        meta=copy.deepcopy(d.get("meta", {})),
        columns=[_column_from_dict(c) for c in d["columns"]],
        primary_key=None if pk is None else _key_from_dict(pk),
        unique_keys=[_key_from_dict(k) for k in d.get("unique_keys", [])],
        foreign_keys=[_fk_from_dict(f) for f in d.get("foreign_keys", [])],
        checks=[_check_from_dict(c) for c in d.get("checks", [])],
        indexes=[_index_from_dict(i) for i in d.get("indexes", [])],
        physical=copy.deepcopy(d.get("physical", {})),
        grants=[_grant_from_dict(g) for g in d.get("grants", [])],
        renamed_from=d.get("renamed_from"),
        original_file_path=d.get("original_file_path"),
    )


def manifest_from_dict(d: dict) -> Manifest:
    metadata = d.get("metadata") or {}
    if "dmt_schema_version" not in metadata:
        raise ManifestFormatError("metadata.dmt_schema_version is missing")
    version = metadata["dmt_schema_version"]
    if version != 1:
        raise ManifestFormatError(
            f"unsupported metadata.dmt_schema_version {version!r} (expected 1)"
        )
    return Manifest(
        metadata=copy.deepcopy(metadata),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        defaults=copy.deepcopy(d.get("defaults", {})),
        nodes={k: _node_from_dict(k, v) for k, v in d.get("nodes", {}).items()},
        api=copy.deepcopy(d.get("api")),
    )


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def write_manifest(m: Manifest, path: str) -> None:
    text = json.dumps(manifest_to_dict(m), indent=2, ensure_ascii=False) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def read_manifest(path: str) -> Manifest:
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise ManifestFormatError(f"{path}: cannot read manifest: {e}") from e
    try:
        return manifest_from_dict(d)
    except ManifestFormatError as e:
        raise ManifestFormatError(f"{path}: {e}") from e


# ---------------------------------------------------------------------------
# Checksums, keys, metadata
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
            with open(pyproject, "rb") as f:
                project = tomllib.load(f).get("project", {})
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
