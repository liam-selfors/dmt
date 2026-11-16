import json

import pytest

import dbt_importer


def _old_manifest():
    return {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v9.json",
            "dbt_version": "1.5.0",
            "project_name": "analytics",
        },
        "nodes": {
            "model.analytics.stg_customer": {
                "unique_id": "model.analytics.stg_customer",
                "resource_type": "model",
                "name": "stg_customer",
                "database": "dw",
                "schema": "analytics",
                "alias": "stg_customer",
                "config": {"materialized": "view"},
                "depends_on": {"nodes": ["source.analytics.core.customer"]},
            }
        },
        "sources": {
            "source.analytics.core.customer": {
                "unique_id": "source.analytics.core.customer",
                "resource_type": "source",
                "name": "customer",
                "source_name": "core",
                "database": "dw",
                "schema": "core",
                "identifier": "customer",
            }
        },
    }


def _make_cases(tmp_path):
    missing = tmp_path / "does_not_exist" / "manifest.json"

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{", encoding="utf-8")

    old = tmp_path / "old_manifest.json"
    old.write_text(json.dumps(_old_manifest()), encoding="utf-8")

    return [("missing", missing), ("invalid_json", bad_json), ("v9", old)]


def test_dbt_import_error_is_value_error():
    assert issubclass(dbt_importer.DbtImportError, ValueError)


@pytest.mark.parametrize("case", ["missing", "invalid_json", "v9"])
def test_read_dbt_manifest_raises_dbt_import_error(tmp_path, case):
    cases = dict(_make_cases(tmp_path))
    path = cases[case]
    with pytest.raises(dbt_importer.DbtImportError) as excinfo:
        dbt_importer.read_dbt_manifest(str(path))
    # R-DBTI-002: the error names the path.
    assert str(path) in str(excinfo.value)