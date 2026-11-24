# hotdocs-criterion: sha256:d53fd9fbe8cf5c39c245b90542d4a4a0411380dfa81de81d582af38291e6e840
import json

import pytest

import dbt_importer


def _write_v9_manifest(path):
    manifest = {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v9.json",
            "project_name": "analytics",
        },
        "nodes": {},
        "sources": {},
    }
    path.write_text(json.dumps(manifest), encoding="utf-8")


def test_missing_path_raises_dbt_import_error(tmp_path):
    missing = tmp_path / "does_not_exist" / "manifest.json"
    assert not missing.exists()
    with pytest.raises(dbt_importer.DbtImportError):
        dbt_importer.read_dbt_manifest(str(missing))


def test_invalid_json_raises_dbt_import_error(tmp_path):
    bad = tmp_path / "manifest.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(dbt_importer.DbtImportError):
        dbt_importer.read_dbt_manifest(str(bad))


def test_schema_version_below_10_raises_dbt_import_error(tmp_path):
    old = tmp_path / "manifest.json"
    _write_v9_manifest(old)
    with pytest.raises(dbt_importer.DbtImportError):
        dbt_importer.read_dbt_manifest(str(old))


def test_each_case_raises_dbt_import_error(tmp_path):
    missing = tmp_path / "missing.json"

    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")

    old = tmp_path / "old.json"
    _write_v9_manifest(old)

    for path in (missing, bad, old):
        with pytest.raises(dbt_importer.DbtImportError):
            dbt_importer.read_dbt_manifest(str(path))


def test_dbt_import_error_is_value_error():
    assert issubclass(dbt_importer.DbtImportError, ValueError)