# hotdocs-criterion: sha256:b122490d92e533692e7c196479073b53a7799cd958877b77cea6f0eb0e3d7446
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
                "fqn": ["analytics", "core", "customer"],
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
                "fqn": ["analytics", "stg_customer"],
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
                "fqn": ["analytics", "fct_orders"],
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
                "fqn": ["analytics", "country_codes"],
            },
        },
        "macros": {},
        "exposures": {},
        "metrics": {},
        "parent_map": {},
        "child_map": {},
    }


def test_read_dbt_manifest_sources_models_and_no_seed(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(_manifest()), encoding="utf-8")

    lineage = dbt_importer.read_dbt_manifest(str(path))

    assert field(lineage, "project_name") == "analytics"

    sources = list(field(lineage, "sources"))
    assert len(sources) == 1
    source = sources[0]
    assert field(source, "unique_id") == SOURCE_ID
    assert field(source, "relation_key") == "dw.core.customer"
    assert field(source, "name") == "customer"
    assert field(source, "source_name") == "core"

    models = list(field(lineage, "models"))
    ids = [field(m, "unique_id") for m in models]
    assert ids == sorted(ids)
    assert set(ids) == {STG_ID, FCT_ID}
    assert len(models) == 2

    by_id = {field(m, "unique_id"): m for m in models}
    stg = by_id[STG_ID]
    fct = by_id[FCT_ID]
    assert field(stg, "name") == "stg_customer"
    assert list(field(stg, "depends_on")) == [SOURCE_ID]
    assert field(stg, "materialized") == "view"
    assert field(stg, "relation_key") == "dw.analytics.stg_customer"
    assert field(fct, "name") == "fct_orders"
    assert list(field(fct, "depends_on")) == [STG_ID]

    all_ids = [field(s, "unique_id") for s in sources] + ids
    assert SEED_ID not in all_ids
    assert not any(i.startswith("seed.") for i in all_ids)
    all_names = [field(s, "name") for s in sources] + [field(m, "name") for m in models]
    assert "country_codes" not in all_names