# hotdocs-criterion: sha256:0527decc31f1772190a17917797077daba4188424bde1fee7167b78a7a34b22c
import json

import dbt_importer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest():
    source_id = "source.analytics.core.customer"
    stg_id = "model.analytics.stg_customer"
    fct_id = "model.analytics.fct_orders"
    seed_id = "seed.analytics.country_codes"
    return {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            "dbt_version": "1.8.0",
            "project_name": "analytics",
        },
        "sources": {
            source_id: {
                "unique_id": source_id,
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
            stg_id: {
                "unique_id": stg_id,
                "resource_type": "model",
                "package_name": "analytics",
                "name": "stg_customer",
                "database": "DW",
                "schema": "analytics",
                "alias": None,
                "config": {"materialized": "view"},
                "depends_on": {"macros": [], "nodes": [source_id]},
            },
            fct_id: {
                "unique_id": fct_id,
                "resource_type": "model",
                "package_name": "analytics",
                "name": "fct_orders",
                "database": "DW",
                "schema": "analytics",
                "alias": "fct_orders",
                "config": {"materialized": "table"},
                "depends_on": {"macros": [], "nodes": [stg_id]},
            },
            seed_id: {
                "unique_id": seed_id,
                "resource_type": "seed",
                "package_name": "analytics",
                "name": "country_codes",
                "database": "DW",
                "schema": "analytics",
                "alias": "country_codes",
                "config": {"materialized": "seed"},
                "depends_on": {"macros": [], "nodes": []},
            },
        },
    }


def test_ac_dbti_001_reads_sources_and_models_not_seeds(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(_manifest()), encoding="utf-8")

    lineage = dbt_importer.read_dbt_manifest(str(path))

    sources = list(field(lineage, "sources"))
    models = list(field(lineage, "models"))

    # sources: exactly one entry, with the lower-cased relation key
    assert len(sources) == 1
    src = sources[0]
    assert field(src, "unique_id") == "source.analytics.core.customer"
    assert field(src, "relation_key") == "dw.core.customer"

    # models: stg_customer and fct_orders, sorted by unique id, with depends_on
    model_ids = [field(m, "unique_id") for m in models]
    assert model_ids == sorted(
        ["model.analytics.stg_customer", "model.analytics.fct_orders"]
    )
    by_id = {field(m, "unique_id"): m for m in models}
    assert list(field(by_id["model.analytics.stg_customer"], "depends_on")) == [
        "source.analytics.core.customer"
    ]
    assert list(field(by_id["model.analytics.fct_orders"], "depends_on")) == [
        "model.analytics.stg_customer"
    ]

    # no seed appears anywhere
    all_ids = [field(s, "unique_id") for s in sources] + model_ids
    assert not any(uid.startswith("seed.") for uid in all_ids)
    assert "seed.analytics.country_codes" not in all_ids