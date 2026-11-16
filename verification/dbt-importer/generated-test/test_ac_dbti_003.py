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
        "unique_id": "source.analytics.core.product",
        "name": "product",
        "source_name": "core",
        "relation_key": "dw.core.product",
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
        "depends_on": ["model.analytics.stg_customer"],
    },
    {
        "unique_id": "model.analytics.stg_product",
        "name": "stg_product",
        "relation_key": "dw.analytics.stg_product",
        "materialized": "view",
        "depends_on": ["source.analytics.core.product"],
    },
]


def _manifest():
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
    return {
        "metadata": {"project_name": "analytics"},
        "nodes": nodes,
        "sources": sources,
    }


def _lineage(tmp_path):
    cls = getattr(dbt_importer, "DbtLineage", None)
    if cls is not None:
        try:
            return cls(
                project_name="analytics",
                sources=[dict(s) for s in SOURCES],
                models=[dict(m, depends_on=list(m["depends_on"])) for m in MODELS],
            )
        except TypeError:
            pass
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(_manifest()), encoding="utf-8")
    return dbt_importer.read_dbt_manifest(str(path))


def test_link_matches_key_without_database_and_unknown_is_empty(tmp_path):
    lineage = _lineage(tmp_path)

    result = dbt_importer.link(lineage, ["core.customer", "core.unknown"])

    assert sorted(result.keys()) == ["core.customer", "core.unknown"]

    customer = result["core.customer"]
    assert list(field(customer, "sources")) == ["source.analytics.core.customer"]
    assert list(field(customer, "models")) == [
        "model.analytics.fct_orders",
        "model.analytics.stg_customer",
    ]

    unknown = result["core.unknown"]
    assert list(field(unknown, "sources")) == []
    assert list(field(unknown, "models")) == []