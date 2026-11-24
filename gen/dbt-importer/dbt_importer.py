"""dbt Importer: read a dbt manifest.json and link dbt lineage to dmt relation keys."""

import json
import re
from dataclasses import dataclass, field


class DbtImportError(ValueError):
    """Raised when a dbt manifest cannot be read."""


@dataclass
class DbtLineage:
    project_name: object = None
    sources: list = field(default_factory=list)
    models: list = field(default_factory=list)


_VERSION_RE = re.compile(r"v(\d+)\.json$")


def _relation_key(node):
    parts = [
        node.get("database"),
        node.get("schema"),
        node.get("identifier") or node.get("name"),
    ]
    return ".".join(str(p) for p in parts if p is not None).lower()


def read_dbt_manifest(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        raise DbtImportError(f"dbt manifest not found: {path}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise DbtImportError(f"invalid JSON in dbt manifest {path}: {exc}")

    metadata = data.get("metadata") or {}
    match = _VERSION_RE.search(str(metadata.get("dbt_schema_version") or ""))
    if match and int(match.group(1)) < 10:
        raise DbtImportError(
            f"unsupported dbt manifest schema version in {path}: "
            f"{metadata.get('dbt_schema_version')} (v10 or later required)"
        )

    sources = [
        {
            "unique_id": source.get("unique_id", uid),
            "name": source.get("name"),
            "source_name": source.get("source_name"),
            "relation_key": _relation_key(source),
        }
        for uid, source in (data.get("sources") or {}).items()
    ]
    models = [
        {
            "unique_id": node.get("unique_id", uid),
            "name": node.get("name"),
            "relation_key": _relation_key(node),
            "materialized": (node.get("config") or {}).get("materialized"),
            "depends_on": list((node.get("depends_on") or {}).get("nodes") or []),
        }
        for uid, node in (data.get("nodes") or {}).items()
        if node.get("resource_type") == "model"
    ]
    sources.sort(key=lambda s: s["unique_id"])
    models.sort(key=lambda m: m["unique_id"])
    return DbtLineage(
        project_name=metadata.get("project_name"),
        sources=sources,
        models=models,
    )


def _strip_database(key):
    parts = key.split(".")
    return ".".join(parts[1:]) if len(parts) == 3 else None


def _keys_match(given, dbt_key):
    a = given.lower()
    b = dbt_key.lower()
    return a == b or _strip_database(a) == b or _strip_database(b) == a


def link(lineage, relation_keys):
    result = {}
    for key in sorted(relation_keys):
        source_ids = {
            s["unique_id"]
            for s in lineage.sources
            if _keys_match(key, s["relation_key"])
        }
        reached = set(source_ids)
        model_ids = set()
        changed = True
        while changed:
            changed = False
            for model in lineage.models:
                uid = model["unique_id"]
                if uid not in model_ids and reached.intersection(model["depends_on"]):
                    model_ids.add(uid)
                    reached.add(uid)
                    changed = True
        result[key] = {"sources": sorted(source_ids), "models": sorted(model_ids)}
    return result
