# hotdocs-criterion: sha256:879669599d83330540efada30068d78e67f74653a348fda657bb42a4f77e9563
import json
import os

import interop_task


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        references: ref('customer')\n"
)


def _write_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML)

    profiles = tmp_path / "profiles"
    profiles.mkdir()
    db_path = str(tmp_path / "dev.duckdb")
    (profiles / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(db_path) + "\n"
    )
    return project, profiles


def _write_dbt_manifest(tmp_path):
    manifest = {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            "dbt_version": "1.8.0",
            "project_name": "j",
        },
        "nodes": {},
        "sources": {
            "source.j.raw.orders": {
                "unique_id": "source.j.raw.orders",
                "resource_type": "source",
                "package_name": "j",
                "database": "dev",
                "schema": "main",
                "name": "orders",
                "identifier": "orders",
                "source_name": "raw",
                "fqn": ["j", "raw", "orders"],
            }
        },
        "macros": {},
        "docs": {},
        "exposures": {},
        "metrics": {},
        "groups": {},
        "selectors": {},
        "disabled": {},
        "parent_map": {"source.j.raw.orders": []},
        "child_map": {"source.j.raw.orders": []},
        "group_map": {},
        "saved_queries": {},
        "semantic_models": {},
        "unit_tests": {},
    }
    path = tmp_path / "dbt_manifest.json"
    path.write_text(json.dumps(manifest))
    return path


def test_dbt_lineage_prints_entity_counts_and_fails_on_missing_manifest(tmp_path, capsys, monkeypatch):
    project, profiles = _write_project(tmp_path)
    dbt_manifest = _write_dbt_manifest(tmp_path)
    monkeypatch.chdir(tmp_path)

    rc = interop_task.main([
        "dbt", "lineage",
        "--project-dir", str(project),
        "--profiles-dir", str(profiles),
        "--dbt-manifest", str(dbt_manifest),
    ])
    out = capsys.readouterr().out
    assert rc == 0
    lines = [line for line in out.splitlines() if line.strip() != ""]
    assert lines == ["orders: 1 source(s), 0 model(s)"]

    assert not os.path.exists(str(tmp_path / "nope.json"))
    rc2 = interop_task.main([
        "dbt", "lineage",
        "--project-dir", str(project),
        "--profiles-dir", str(profiles),
        "--dbt-manifest", "nope.json",
    ])
    captured = capsys.readouterr()
    assert rc2 == 1
    assert captured.err.strip() != ""