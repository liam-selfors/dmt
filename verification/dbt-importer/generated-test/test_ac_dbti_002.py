# hotdocs-criterion: sha256:ec7d96222fc752d305785f6e0da8dc513bc2ca56ea427da0f8f594b4aaebc2e9
import json

import pytest

import dbt_importer


def _old_manifest():
    return {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v9.json",
            "project_name": "analytics",
        },
        "nodes": {},
        "sources": {},
        "parent_map": {},
        "child_map": {},
    }


def _cases(tmp_path):
    missing = tmp_path / "does_not_exist" / "manifest.json"

    invalid = tmp_path / "invalid" / "manifest.json"
    invalid.parent.mkdir(parents=True)
    invalid.write_text("{", encoding="utf-8")

    old = tmp_path / "old" / "manifest.json"
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps(_old_manifest()), encoding="utf-8")

    return [("missing", missing), ("invalid-json", invalid), ("schema-v9", old)]


def test_ac_dbti_002_read_dbt_manifest_rejects_bad_inputs(tmp_path):
    assert issubclass(dbt_importer.DbtImportError, ValueError)

    for label, path in _cases(tmp_path):
        with pytest.raises(dbt_importer.DbtImportError) as excinfo:
            dbt_importer.read_dbt_manifest(str(path))
        message = str(excinfo.value)
        assert str(path) in message, (
            "DbtImportError for " + repr(label) + " does not name the path: " + repr(message)
        )


@pytest.mark.parametrize("label", ["missing", "invalid-json", "schema-v9"])
def test_ac_dbti_002_each_case_raises_dbt_import_error(tmp_path, label):
    cases = dict(_cases(tmp_path))
    path = cases[label]
    with pytest.raises(dbt_importer.DbtImportError):
        dbt_importer.read_dbt_manifest(str(path))