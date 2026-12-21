# hotdocs-criterion: sha256:f6f38cdb183628a261503829b689fe7b4438a14d9e357adbe00c55c243e41df4
import json

import interop_task


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        references: ref('customer')\n"
)


def _write_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YAML)
    db_path = str(root / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      database: dev\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)
    return project


def _write_dbt_manifest(root):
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
        "exposures": {},
        "metrics": {},
        "parent_map": {"source.j.raw.orders": []},
        "child_map": {"source.j.raw.orders": []},
    }
    path = root / "manifest.json"
    path.write_text(json.dumps(manifest))
    return path


def test_dbt_lineage_prints_entity_links_and_fails_on_missing_manifest(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    project = _write_project(tmp_path)
    dbt_manifest = _write_dbt_manifest(tmp_path)

    capsys.readouterr()
    rc = interop_task.main(
        [
            "dbt",
            "lineage",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
            "--dbt-manifest",
            str(dbt_manifest),
        ]
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    lines = [line for line in out.out.splitlines() if line.strip() != ""]
    assert lines == ["orders: 1 source(s), 0 model(s)"], out.out

    rc2 = interop_task.main(
        [
            "dbt",
            "lineage",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
            "--dbt-manifest",
            "nope.json",
        ]
    )
    out2 = capsys.readouterr()
    assert rc2 == 1
    assert out2.err.strip() != ""