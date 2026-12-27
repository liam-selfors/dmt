# hotdocs-criterion: sha256:da0192d9e34e7c20fd723023e1053088ae9a2fe533b5c3d5a7700dd502cfa0bd
import json
import os

import interop_task


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def build_project(root):
    project_dir = os.path.join(root, "proj")
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      path: " + repr(":memory:") + "\n",
    )
    write(
        os.path.join(project_dir, "models", "customer.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    schema: main\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: customer_name\n"
        + "        type: varchar(100)\n",
    )
    return project_dir


def build_dbt_manifest(root):
    source_id = "source.analytics.main.customer"
    model_id = "model.analytics.stg_customer"
    manifest = {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            "dbt_version": "1.8.0",
            "project_name": "analytics",
        },
        "nodes": {
            model_id: {
                "unique_id": model_id,
                "resource_type": "model",
                "package_name": "analytics",
                "name": "stg_customer",
                "database": None,
                "schema": "main",
                "alias": "stg_customer",
                "identifier": "stg_customer",
                "config": {"materialized": "view"},
                "depends_on": {"nodes": [source_id], "macros": []},
            }
        },
        "sources": {
            source_id: {
                "unique_id": source_id,
                "resource_type": "source",
                "package_name": "analytics",
                "name": "customer",
                "source_name": "main",
                "database": None,
                "schema": "main",
                "identifier": "customer",
            }
        },
        "parent_map": {model_id: [source_id], source_id: []},
        "child_map": {source_id: [model_id], model_id: []},
    }
    path = os.path.join(root, "dbt", "manifest.json")
    write(path, json.dumps(manifest, indent=2))
    return path


def test_ac_itask_005_dbt_lineage_lists_sources_and_models(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    root = str(tmp_path)
    project_dir = build_project(root)
    manifest_path = build_dbt_manifest(root)

    rc = interop_task.main(
        ["dbt", "lineage", "--project-dir", project_dir, "--dbt-manifest", manifest_path]
    )
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = out.splitlines()
    assert "customer: 1 source(s), 1 model(s)" in [line.strip() for line in lines], out

    header_index = next(
        i for i, line in enumerate(lines)
        if line.strip() == "customer: 1 source(s), 1 model(s)"
    )
    following = lines[header_index + 1:]
    indented_model_lines = [
        line for line in following
        if line[:1].isspace() and "model.analytics.stg_customer" in line
    ]
    assert indented_model_lines, out