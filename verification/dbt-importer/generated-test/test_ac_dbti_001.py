# hotdocs-criterion: sha256:576ad96e9fad1116acdc7b2f8201d9ef3b4ac31d820923811e512797386f4660
import json

import dbt_importer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SOURCE_ID = "source.analytics.core.customer"
STG_ID = "model.analytics.stg_customer"
FCT_ID = "model.analytics.fct_orders"
SEED_ID = "seed.analytics.country_codes"


def build_manifest():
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
                "fqn": ["analytics", "core", "customer"],
            }
        },
        "nodes": {
            FCT_ID: {
                "unique_id": FCT_ID,
                "resource_type": "model",
                "package_name": "analytics",
                "name": "fct_orders",
                "alias": "fct_orders",
                "database": "DW",
                "schema": "ANALYTICS",
                "config": {"materialized": "table"},
                "depends_on": {"macros": [], "nodes": [STG_ID]},
                "fqn": ["analytics", "fct_orders"],
            },
            STG_ID: {
                "unique_id": STG_ID,
                "resource_type": "model",
                "package_name": "analytics",
                "name": "stg_customer",
                "alias": None,
                "database": "DW",
                "schema": "ANALYTICS",
                "config": {"materialized": "view"},
                "depends_on": {"macros": [], "nodes": [SOURCE_ID]},
                "fqn": ["analytics", "stg_customer"],
            },
            SEED_ID: {
                "unique_id": SEED_ID,
                "resource_type": "seed",
                "package_name": "analytics",
                "name": "country_codes",
                "alias": "country_codes",
                "database": "DW",
                "schema": "ANALYTICS",
                "config": {"materialized": "seed"},
                "depends_on": {"macros": [], "nodes": []},
                "fqn": ["analytics", "country_codes"],
            },
        },
    }


def test_ac_dbti_001_reads_sources_and_models_without_seeds(tmp_path):
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(build_manifest()), encoding="utf-8")

    lineage = dbt_importer.read_dbt_manifest(str(manifest_path))

    sources = list(field(lineage, "sources"))
    models = list(field(lineage, "models"))

    # Exactly one source, with the lower-cased relation key.
    assert len(sources) == 1
    source = sources[0]
    assert field(source, "unique_id") == SOURCE_ID
    assert field(source, "relation_key") == "dw.core.customer"

    # Both models present, sorted by unique id, with their depends_on.
    model_ids = [field(m, "unique_id") for m in models]
    assert model_ids == [FCT_ID, STG_ID]
    by_id = {field(m, "unique_id"): m for m in models}
    assert list(field(by_id[STG_ID], "depends_on")) == [SOURCE_ID]
    assert list(field(by_id[FCT_ID], "depends_on")) == [STG_ID]

    # The seed appears nowhere.
    all_ids = [field(s, "unique_id") for s in sources] + model_ids
    assert SEED_ID not in all_ids
    assert all("country_codes" != field(m, "name") for m in models)