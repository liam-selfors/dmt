# hotdocs-criterion: sha256:cf2b0f336981763939a8670a555a009f2899ddf04a2a6f41e9eb59cb28c8e2de
import json

import pytest

import dbt_importer


def _valid_shaped_manifest(schema_version):
    return {
        "metadata": {
            "dbt_schema_version": schema_version,
            "dbt_version": "1.5.0",
            "generated_at": "2024-01-01T00:00:00Z",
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
                "identifier": None,
                "config": {"materialized": "view"},
                "depends_on": {
                    "nodes": ["source.analytics.core.customer"],
                    "macros": [],
                },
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


def test_missing_file_raises_dbt_import_error(tmp_path):
    path = tmp_path / "does_not_exist" / "manifest.json"
    assert not path.exists()
    with pytest.raises(dbt_importer.DbtImportError):
        dbt_importer.read_dbt_manifest(str(path))


def test_invalid_json_raises_dbt_import_error(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(dbt_importer.DbtImportError):
        dbt_importer.read_dbt_manifest(str(path))


def test_schema_version_v9_raises_dbt_import_error(tmp_path):
    path = tmp_path / "manifest.json"
    manifest = _valid_shaped_manifest("https://schemas.getdbt.com/dbt/manifest/v9.json")
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(dbt_importer.DbtImportError):
        dbt_importer.read_dbt_manifest(str(path))


def test_dbt_import_error_is_value_error():
    assert issubclass(dbt_importer.DbtImportError, ValueError)