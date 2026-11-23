# hotdocs-criterion: sha256:a61afb1a0844521451cb0e7d2728c785747b1f8db3188ede76f54f7e3a7822fe
import dbt_importer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_lineage():
    sources = [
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
    models = [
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
    return dbt_importer.DbtLineage(
        project_name="analytics", sources=sources, models=models
    )


def test_ac_dbti_003_link_matches_without_database_part():
    lineage = make_lineage()

    result = dbt_importer.link(lineage, ["core.customer", "core.unknown"])

    assert set(result.keys()) == {"core.customer", "core.unknown"}

    customer = result["core.customer"]
    assert list(field(customer, "sources")) == ["source.analytics.core.customer"]
    assert sorted(field(customer, "models")) == [
        "model.analytics.fct_orders",
        "model.analytics.stg_customer",
    ]

    unknown = result["core.unknown"]
    assert list(field(unknown, "sources")) == []
    assert list(field(unknown, "models")) == []