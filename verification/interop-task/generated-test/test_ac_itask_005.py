# hotdocs-criterion: sha256:464232df719f0fcbe47e818c195bc08a4f82cbf76bd8ddad371c995b7b18ee38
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
    "      path: ':memory:'\n"
    "      schema: main\n"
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
        },
        "nodes": {
            MODEL_ID: {
                "unique_id": MODEL_ID,
                "resource_type": "model",
                "package_name": "analytics",
                "name": "stg_customer",
                "database": None,
                "schema": "main",
                "alias": "stg_customer",
                "config": {"materialized": "view"},
                "depends_on": {"macros": [], "nodes": [SOURCE_ID]},
                "fqn": ["analytics", "stg_customer"],
            }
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
                "fqn": ["analytics", "main", "customer"],
            }
        },
        "exposures": {},
        "metrics": {},
        "macros": {},
        "parent_map": {MODEL_ID: [SOURCE_ID], SOURCE_ID: []},
        "child_map": {SOURCE_ID: [MODEL_ID], MODEL_ID: []},
    }


def test_ac_itask_005_dbt_lineage_prints_entity_links(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project = tmp_path / "project"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "customer.yml").write_text(MODEL_YML)

    manifest_path = tmp_path / "dbt" / "manifest.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(json.dumps(_dbt_manifest(), indent=2))

    monkeypatch.chdir(tmp_path)

    rc = interop_task.main(
        [
            "dbt",
            "lineage",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
            "--dbt-manifest",
            str(manifest_path),
        ]
    )
    captured = capsys.readouterr()
    out = captured.out

    assert rc == 0, "exit code " + repr(rc) + "; stdout=" + repr(out) + "; stderr=" + repr(captured.err)

    lines = out.splitlines()
    header = "customer: 1 source(s), 1 model(s)"
    assert header in [ln.strip() for ln in lines], "missing header line in " + repr(out)

    idx = [ln.strip() for ln in lines].index(header)
    following = lines[idx + 1:]
    indented_model_lines = [
        ln for ln in following
        if ln[:1].isspace() and ln.strip() == MODEL_ID
    ]
    assert indented_model_lines, "missing indented model id line after header in " + repr(out)
    # The header itself is the entity name, not its unique id.
    assert not any(ln.strip().startswith("entity.shop.customer:") for ln in lines)
    assert os.path.isfile(str(manifest_path))