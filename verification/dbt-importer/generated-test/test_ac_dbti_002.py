# hotdocs-criterion: sha256:ad34d68b46902fbd5eb58b502488973e9dbd903c38350f19ad93cd9bdfc72b4c
import json

import pytest

import dbt_importer


def _write_missing(tmp_path):
    return str(tmp_path / "does_not_exist" / "manifest.json")


def _write_invalid_json(tmp_path):
    path = tmp_path / "invalid.json"
    path.write_text("{", encoding="utf-8")
    return str(path)


def _write_old_manifest(tmp_path):
    path = tmp_path / "old_manifest.json"
    manifest = {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v9.json",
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
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return str(path)


@pytest.mark.parametrize(
    "builder",
    [_write_missing, _write_invalid_json, _write_old_manifest],
    ids=["missing-file", "invalid-json", "schema-v9"],
)
def test_read_dbt_manifest_raises_dbt_import_error(tmp_path, builder):
    path = builder(tmp_path)
    with pytest.raises(dbt_importer.DbtImportError) as excinfo:
        dbt_importer.read_dbt_manifest(path)
    assert isinstance(excinfo.value, ValueError)
    assert path in str(excinfo.value)