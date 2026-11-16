"""dbt Importer: read a dbt manifest.json and link dbt lineage to dmt relation keys."""

import json
import re
from dataclasses import dataclass, field

__all__ = ["DbtLineage", "DbtImportError", "read_dbt_manifest", "link"]

_SCHEMA_VERSION_RE = re.compile(r"v(\d+)\.json$")


class DbtImportError(ValueError):
    """Raised when a dbt manifest cannot be read."""


@dataclass
class DbtLineage:
    project_name: object = None
    sources: list = field(default_factory=list)
    models: list = field(default_factory=list)


def _relation_key(node):
    parts = []
    database = node.get("database")
    if database is not None:
        parts.append(str(database))
    parts.append(str(node.get("schema")))
    parts.append(str(node.get("identifier") or node.get("name")))
    return ".".join(parts).lower()


def read_dbt_manifest(path):
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        raise DbtImportError("dbt manifest not found: %s" % path)
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise DbtImportError("invalid JSON in dbt manifest %s: %s" % (path, exc))

    metadata = data.get("metadata") or {}
    version_url = metadata.get("dbt_schema_version")
    if isinstance(version_url, str):
        match = _SCHEMA_VERSION_RE.search(version_url)
        if match and int(match.group(1)) < 10:
            raise DbtImportError(
                "unsupported dbt manifest schema version %s in %s (v10 or later required)"
                % (version_url, path)
            )

    sources = []
    for unique_id, node in (data.get("sources") or {}).items():
        sources.append({
            "unique_id": unique_id,
            "name": node.get("name"),
            "source_name": node.get("source_name"),
            "relation_key": _relation_key(node),
        })

    models = []
    for unique_id, node in (data.get("nodes") or {}).items():
        if node.get("resource_type") != "model":
            continue
        models.append({
            "unique_id": unique_id,
            "name": node.get("name"),
            "relation_key": _relation_key(node),
            "materialized": (node.get("config") or {}).get("materialized"),
            "depends_on": list((node.get("depends_on") or {}).get("nodes") or []),
        })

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


def _keys_match(dbt_key, given_key):
    dbt_key = dbt_key.lower()
    given_key = given_key.lower()
    return (
        dbt_key == given_key
        or _strip_database(dbt_key) == given_key
        or _strip_database(given_key) == dbt_key
    )


def link(lineage, relation_keys):
    result = {}
    for key in sorted(relation_keys):
        source_ids = sorted(
            s["unique_id"] for s in lineage.sources if _keys_match(s["relation_key"], key)
        )
        reached = set(source_ids)
        model_ids = set()
        changed = True
        while changed:
            changed = False
            for model in lineage.models:
                uid = model["unique_id"]
                if uid in model_ids:
                    continue
                if any(dep in reached for dep in model["depends_on"]):
                    model_ids.add(uid)
                    reached.add(uid)
                    changed = True
        result[key] = {"sources": source_ids, "models": sorted(model_ids)}
    return result
