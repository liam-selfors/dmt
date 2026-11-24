# hotdocs-criterion: sha256:37503006dfd893713abea11badf3785cd9713c9feb9eb0c57e0b1b5b3ac3f9eb
import json

import dbt_importer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SOURCES = [
    {
        "unique_id": "source.analytics.core.customer",
        "name": "customer",
        "source_name": "core",
        "relation_key": "dw.core.customer",
    },
    {
        "unique_id": "source.analytics.core.orders",
        "name": "orders",
        "source_name": "core",
        "relation_key": "dw.core.orders",
    },
]

MODELS = [
    {
        "unique_id": "model.analytics.stg_customer",
        "name": "stg_customer",
        "relation_key": "dw.analytics.stg_customer",
        "materialized": "view",
        "depends_on": ["source.analytics.core.customer"],
    },
    {
        "unique_id": "model.analytics.fct_orders",
        "name": "fct_orders",
        "relation_key": "dw.analytics.fct_orders",
        "materialized": "table",
        "depends_on": ["model.analytics.stg_customer", "model.analytics.stg_orders"],
    },
    {
        "unique_id": "model.analytics.stg_orders",
        "name": "stg_orders",
        "relation_key": "dw.analytics.stg_orders",
        "materialized": "view",
        "depends_on": ["source.analytics.core.orders"],
    },
]


def _manifest_document():
    sources = {}
    for s in SOURCES:
        sources[s["unique_id"]] = {
            "unique_id": s["unique_id"],
            "resource_type": "source",
            "package_name": "analytics",
            "name": s["name"],
            "source_name": s["source_name"],
            "database": "dw",
            "schema": "core",
            "identifier": s["name"],
        }
    nodes = {}
    for m in MODELS:
        nodes[m["unique_id"]] = {
            "unique_id": m["unique_id"],
            "resource_type": "model",
            "package_name": "analytics",
            "name": m["name"],
            "database": "dw",
            "schema": "analytics",
            "alias": m["name"],
            "config": {"materialized": m["materialized"]},
            "depends_on": {"nodes": list(m["depends_on"]), "macros": []},
        }
    return {
        "metadata": {"project_name": "analytics", "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json"},
        "nodes": nodes,
        "sources": sources,
    }


def _build_lineage(tmp_path):
    cls = getattr(dbt_importer, "DbtLineage", None)
    if cls is not None:
        return cls(
            project_name="analytics",
            sources=[dict(s) for s in SOURCES],
            models=[dict(m) for m in MODELS],
        )
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(_manifest_document()), encoding="utf-8")
    return dbt_importer.read_dbt_manifest(str(path))


def test_ac_dbti_003_link_matches_without_database_part(tmp_path):
    lineage = _build_lineage(tmp_path)

    result = dbt_importer.link(lineage, ["core.customer", "core.unknown"])

    assert "core.customer" in result
    assert "core.unknown" in result

    customer = result["core.customer"]
    assert list(field(customer, "sources")) == ["source.analytics.core.customer"]
    assert list(field(customer, "models")) == [
        "model.analytics.fct_orders",
        "model.analytics.stg_customer",
    ]

    unknown = result["core.unknown"]
    assert list(field(unknown, "sources")) == []
    assert list(field(unknown, "models")) == []