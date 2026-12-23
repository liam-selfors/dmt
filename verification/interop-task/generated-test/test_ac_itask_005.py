# hotdocs-criterion: sha256:ab24e40868a49f5bcde93c2632d01bd76e7d7879654be5ce0b253b03efdb2a97
import json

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
    "      - name: customer_name\n"
    "        type: varchar(100)\n"
    "    primary_key: [customer_id]\n"
)

SOURCE_ID = "source.analytics.main.customer"
MODEL_ID = "model.analytics.stg_customer"


def _dbt_manifest():
    return {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            "dbt_version": "1.8.0",
            "project_name": "analytics",
            "adapter_type": "duckdb",
        },
        "nodes": {
            MODEL_ID: {
                "unique_id": MODEL_ID,
                "resource_type": "model",
                "package_name": "analytics",
                "name": "stg_customer",
                "fqn": ["analytics", "stg_customer"],
                "database": None,
                "schema": "main",
                "alias": "stg_customer",
                "identifier": "stg_customer",
                "relation_name": "main.stg_customer",
                "config": {"materialized": "view", "enabled": True},
                "depends_on": {"macros": [], "nodes": [SOURCE_ID]},
            }
        },
        "sources": {
            SOURCE_ID: {
                "unique_id": SOURCE_ID,
                "resource_type": "source",
                "package_name": "analytics",
                "name": "customer",
                "source_name": "main",
                "fqn": ["analytics", "main", "customer"],
                "database": None,
                "schema": "main",
                "identifier": "customer",
                "relation_name": "main.customer",
            }
        },
        "parent_map": {MODEL_ID: [SOURCE_ID], SOURCE_ID: []},
        "child_map": {SOURCE_ID: [MODEL_ID], MODEL_ID: []},
    }


def test_ac_itask_005_dbt_lineage_prints_entity_links(tmp_path, capsys, monkeypatch):
    project = tmp_path / "project"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "customer.yml").write_text(MODEL_YML)

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(_dbt_manifest()))

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project)

    rc = interop_task.main(
        ["dbt", "lineage", "--project-dir", str(project), "--dbt-manifest", str(manifest_path)]
    )
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = out.splitlines()
    assert "customer: 1 source(s), 1 model(s)" in lines, out

    idx = lines.index("customer: 1 source(s), 1 model(s)")
    following = lines[idx + 1:]
    assert following, out
    model_line = following[0]
    assert model_line != model_line.lstrip(), "model line must be indented: " + repr(model_line)
    assert model_line.strip() == MODEL_ID, out