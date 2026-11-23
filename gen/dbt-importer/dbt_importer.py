"""dbt Importer: read a dbt manifest.json and link dbt lineage to dmt relation keys."""

import json
import re
from dataclasses import dataclass, field

__all__ = ["DbtImportError", "DbtLineage", "read_dbt_manifest", "link"]


class DbtImportError(ValueError):
    """Raised when a dbt manifest cannot be read."""


@dataclass
class DbtLineage:
    project_name: object = None
    sources: list = field(default_factory=list)
    models: list = field(default_factory=list)


_VERSION_RE = re.compile(r"v(\d+)\.json$")


def _relation_key(node):
    name = node.get("identifier") or node.get("name")
    parts = [node.get("database"), node.get("schema"), name]
    if parts[0] is None:
        parts = parts[1:]
    return ".".join(str(p) for p in parts).lower()


def read_dbt_manifest(path: str) -> DbtLineage:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise DbtImportError(f"cannot read dbt manifest {path}: {exc}") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise DbtImportError(f"invalid JSON in dbt manifest {path}: {exc}") from exc

    metadata = data.get("metadata") or {}
    version = metadata.get("dbt_schema_version") or ""
    match = _VERSION_RE.search(version)
    if match and int(match.group(1)) < 10:
        raise DbtImportError(
            f"unsupported dbt manifest schema version in {path}: {version}"
        )

    sources = []
    for uid, node in (data.get("sources") or {}).items():
        sources.append(
            {
                "unique_id": node.get("unique_id", uid),
                "name": node.get("name"),
                "source_name": node.get("source_name"),
                "relation_key": _relation_key(node),
            }
        )

    models = []
    for uid, node in (data.get("nodes") or {}).items():
        if node.get("resource_type") != "model":
            continue
        models.append(
            {
                "unique_id": node.get("unique_id", uid),
                "name": node.get("name"),
                "relation_key": _relation_key(node),
                "materialized": (node.get("config") or {}).get("materialized"),
                "depends_on": list((node.get("depends_on") or {}).get("nodes") or []),
            }
        )

    sources.sort(key=lambda s: s["unique_id"])
    models.sort(key=lambda m: m["unique_id"])
    return DbtLineage(
        project_name=metadata.get("project_name"),
        sources=sources,
        models=models,
    )


def _strip_database(key):
    parts = key.split(".")
    if len(parts) == 3:
        return ".".join(parts[1:])
    return key


def _matches(given, dbt_key):
    return (
        given == dbt_key
        or _strip_database(given) == dbt_key
        or _strip_database(dbt_key) == given
    )


def link(lineage: DbtLineage, relation_keys: list) -> dict:
    result = {}
    for key in sorted(relation_keys):
        given = key.lower()
        matched = {
            s["unique_id"]
            for s in lineage.sources
            if _matches(given, s["relation_key"])
        }
        reached = set(matched)
        found_models = set()
        changed = True
        while changed:
            changed = False
            for model in lineage.models:
                uid = model["unique_id"]
                if uid in found_models:
                    continue
                if any(dep in reached for dep in model["depends_on"]):
                    found_models.add(uid)
                    reached.add(uid)
                    changed = True
        result[key] = {
            "sources": sorted(matched),
            "models": sorted(found_models),
        }
    return result
