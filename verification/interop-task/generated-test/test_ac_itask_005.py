# hotdocs-criterion: sha256:724b9cadd65a0949ae68662692e37509cdc9a300c9e1155f6db9fc221d1c6fd8
"""AC-ITASK-005: `dmt dbt lineage` links a dbt manifest to the project's entities.

Given a project with schema main and a dbt manifest.json whose source
main.customer feeds model stg_customer, running
main(["dbt", "lineage", "--project-dir", dir, "--dbt-manifest", path])
returns 0 and prints "customer: 1 source(s), 1 model(s)" followed by an
indented line holding the stg_customer model id.
"""

import json

import interop_task


MODEL_ID = "model.analytics.stg_customer"
SOURCE_ID = "source.analytics.main.customer"


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
        "profile: shop\n",
        encoding="utf-8",
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: ':memory:'\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "customer.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    schema: main\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "        primary_key: true\n",
        encoding="utf-8",
    )


def _write_dbt_manifest(path):
    manifest = {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            "dbt_version": "1.8.0",
            "project_name": "analytics",
        },
        "nodes": {
            MODEL_ID: {
                "unique_id": MODEL_ID,
                "resource_type": "model",
                "package_name": "analytics",
                "name": "stg_customer",
                "database": None,
                "schema": "analytics",
                "alias": "stg_customer",
                "identifier": "stg_customer",
                "relation_name": "analytics.stg_customer",
                "config": {"materialized": "view"},
                "depends_on": {"macros": [], "nodes": [SOURCE_ID]},
            },
        },
        "sources": {
            SOURCE_ID: {
                "unique_id": SOURCE_ID,
                "resource_type": "source",
                "package_name": "analytics",
                "name": "customer",
                "source_name": "main",
                "database": None,
                "schema": "main",
                "identifier": "customer",
                "relation_name": "main.customer",
            },
        },
        "macros": {},
        "exposures": {},
        "metrics": {},
        "parent_map": {MODEL_ID: [SOURCE_ID], SOURCE_ID: []},
        "child_map": {SOURCE_ID: [MODEL_ID], MODEL_ID: []},
    }
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def test_dbt_lineage_prints_entity_links(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = tmp_path / "project"
    _write_project(project_dir)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project_dir))

    dbt_manifest = tmp_path / "manifest.json"
    _write_dbt_manifest(dbt_manifest)

    code = interop_task.main(
        [
            "dbt",
            "lineage",
            "--project-dir",
            str(project_dir),
            "--dbt-manifest",
            str(dbt_manifest),
        ]
    )
    captured = capsys.readouterr()
    out = captured.out

    assert code == 0, "exit code " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + captured.err

    lines = out.splitlines()
    header = "customer: 1 source(s), 1 model(s)"
    assert header in [line.strip() for line in lines], out

    header_index = next(i for i, line in enumerate(lines) if line.strip() == header)
    following = lines[header_index + 1:]
    model_lines = [
        line for line in following
        if MODEL_ID in line and line[:1] in (" ", "\t")
    ]
    assert model_lines, "no indented line with " + repr(MODEL_ID) + " in:\n" + out
    assert model_lines[0].strip() == MODEL_ID, out