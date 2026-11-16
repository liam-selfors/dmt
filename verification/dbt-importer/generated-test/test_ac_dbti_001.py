import json

import dbt_importer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SOURCE_ID = "source.analytics.core.customer"
STG_ID = "model.analytics.stg_customer"
FCT_ID = "model.analytics.fct_orders"
SEED_ID = "seed.analytics.country_codes"


def _manifest():
    return {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            "dbt_version": "1.8.0",
            "project_name": "analytics",
        },
        "sources": {
            SOURCE_ID: {
                "unique_id": SOURCE_ID,
                "resource_type": "source",
                "package_name": "analytics",
                "name": "customer",
                "source_name": "core",
                "database": "DW",
                "schema": "CORE",
                "identifier": "customer",
            }
        },
        "nodes": {
            STG_ID: {
                "unique_id": STG_ID,
                "resource_type": "model",
                "package_name": "analytics",
                "name": "stg_customer",
                "database": "DW",
                "schema": "ANALYTICS",
                "alias": None,
                "config": {"materialized": "view"},
                "depends_on": {"macros": [], "nodes": [SOURCE_ID]},
            },
            FCT_ID: {
                "unique_id": FCT_ID,
                "resource_type": "model",
                "package_name": "analytics",
                "name": "fct_orders",
                "database": "DW",
                "schema": "ANALYTICS",
                "alias": "fct_orders",
                "config": {"materialized": "table"},
                "depends_on": {"macros": [], "nodes": [STG_ID]},
            },
            SEED_ID: {
                "unique_id": SEED_ID,
                "resource_type": "seed",
                "package_name": "analytics",
                "name": "country_codes",
                "database": "DW",
                "schema": "ANALYTICS",
                "alias": "country_codes",
                "config": {"materialized": "seed"},
                "depends_on": {"macros": [], "nodes": []},
            },
        },
    }


def test_read_dbt_manifest_sources_and_models(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(_manifest()), encoding="utf-8")

    lineage = dbt_importer.read_dbt_manifest(str(path))

    sources = list(field(lineage, "sources"))
    models = list(field(lineage, "models"))

    # Exactly one source, with the lower-cased relation key.
    assert len(sources) == 1
    assert field(sources[0], "unique_id") == SOURCE_ID
    assert field(sources[0], "relation_key") == "dw.core.customer"

    # Both models, sorted by unique id, with their depends_on.
    model_ids = [field(m, "unique_id") for m in models]
    assert model_ids == sorted([STG_ID, FCT_ID])
    by_id = {field(m, "unique_id"): m for m in models}
    assert list(field(by_id[STG_ID], "depends_on")) == [SOURCE_ID]
    assert list(field(by_id[FCT_ID], "depends_on")) == [STG_ID]

    # No seed appears anywhere.
    all_ids = [field(s, "unique_id") for s in sources] + model_ids
    assert SEED_ID not in all_ids
    assert all(not i.startswith("seed.") for i in all_ids)