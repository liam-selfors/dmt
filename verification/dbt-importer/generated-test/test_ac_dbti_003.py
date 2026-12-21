# hotdocs-criterion: sha256:0d83ae1b55902e17dc83a00193b46c16a4076b1fe686b21d00b38f3f331f13e2
"""AC-DBTI-003: link matches relation keys ignoring the database part and case."""

import dbt_importer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _lineage():
    return dbt_importer.DbtLineage(
        project_name="analytics",
        sources=[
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
        ],
        models=[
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
        ],
    )


def test_ac_dbti_003_link_matches_without_database_part():
    result = dbt_importer.link(_lineage(), ["core.customer", "core.unknown"])

    assert set(result.keys()) == {"core.customer", "core.unknown"}

    customer = result["core.customer"]
    assert sorted(field(customer, "sources")) == ["source.analytics.core.customer"]
    assert sorted(field(customer, "models")) == [
        "model.analytics.fct_orders",
        "model.analytics.stg_customer",
    ]

    unknown = result["core.unknown"]
    assert list(field(unknown, "sources")) == []
    assert list(field(unknown, "models")) == []