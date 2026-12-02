# hotdocs-criterion: sha256:30dbb02713692ec93e3709ad6a4d159f16de3e93a58844b99aa0f147ed380f58
import json
import os

import interop_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_name\n"
    "        type: string\n"
)


def _dbt_manifest():
    source_id = "source.analytics.main.customer"
    model_id = "model.analytics.stg_customer"
    return {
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
                "alias": "stg_customer",
                "database": None,
                "schema": "main",
                "fqn": ["analytics", "stg_customer"],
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
                "identifier": "customer",
                "database": None,
                "schema": "main",
                "fqn": ["analytics", "main", "customer"],
            }
        },
        "parent_map": {model_id: [source_id], source_id: []},
        "child_map": {source_id: [model_id], model_id: []},
    }


def test_dbt_lineage_prints_entity_links(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = tmp_path / "project"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "customer.yml").write_text(MODEL_YML)

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(_dbt_manifest()))

    monkeypatch.chdir(project)

    rc = interop_task.main(
        ["dbt", "lineage", "--project-dir", str(project),
         "--dbt-manifest", str(manifest_path)]
    )
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = out.splitlines()
    assert "customer: 1 source(s), 1 model(s)" in [l.strip() for l in lines], out

    header_index = next(
        i for i, l in enumerate(lines)
        if l.strip() == "customer: 1 source(s), 1 model(s)"
    )
    following = lines[header_index + 1:]
    assert following, out
    model_line = following[0]
    assert model_line != model_line.lstrip(), "model line is not indented: " + repr(model_line)
    assert model_line.strip() == "model.analytics.stg_customer", out