# hotdocs-criterion: sha256:352ca5b2d8f5b139c59bc3068ae29b4d5ca72e105f403ca46f91e127c5a4175a
import dbt_importer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_lineage():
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
                "unique_id": "source.analytics.core.orders",
                "name": "orders",
                "source_name": "core",
                "relation_key": "dw.core.orders",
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
                "unique_id": "model.analytics.stg_orders",
                "name": "stg_orders",
                "relation_key": "dw.analytics.stg_orders",
                "materialized": "view",
                "depends_on": ["source.analytics.core.orders"],
            },
            {
                "unique_id": "model.analytics.fct_orders",
                "name": "fct_orders",
                "relation_key": "dw.analytics.fct_orders",
                "materialized": "table",
                "depends_on": [
                    "model.analytics.stg_customer",
                    "model.analytics.stg_orders",
                ],
            },
        ],
    )


def test_ac_dbti_003_link_matches_without_database_part():
    lineage = make_lineage()

    result = dbt_importer.link(lineage, ["core.customer", "core.unknown"])

    assert set(result.keys()) == {"core.customer", "core.unknown"}

    customer = result["core.customer"]
    assert list(field(customer, "sources")) == ["source.analytics.core.customer"]
    assert list(field(customer, "models")) == [
        "model.analytics.fct_orders",
        "model.analytics.stg_customer",
    ]

    unknown = result["core.unknown"]
    assert list(field(unknown, "sources")) == []
    assert list(field(unknown, "models")) == []