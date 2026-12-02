# hotdocs-criterion: sha256:a18791f4fa65f57304e371ad32c98eae87e700fa2830d3717d01739cf6503a9a
import json

import interop_task


def _write_project(tmp_path):
    proj = tmp_path / "shop"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(proj / "dev.duckdb")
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
    (proj / "profiles.yml").write_text(profiles)
    model = (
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
    (proj / "models" / "shop.yml").write_text(model)
    return proj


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
        "parent_map": {"source.j.raw.orders": []},
        "child_map": {"source.j.raw.orders": []},
    }
    path = tmp_path / "dbt_manifest" / "manifest.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(manifest))
    return path


def test_dbt_lineage_prints_links_and_fails_on_missing_manifest(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    proj = _write_project(tmp_path)
    manifest_path = _write_dbt_manifest(tmp_path)

    capsys.readouterr()
    rc = interop_task.main(
        ["dbt", "lineage", "--project-dir", str(proj), "--dbt-manifest", str(manifest_path)]
    )
    out = capsys.readouterr().out
    assert rc == 0
    lines = [line for line in out.splitlines() if line.strip() != ""]
    assert lines == ["orders: 1 source(s), 0 model(s)"]

    rc2 = interop_task.main(
        ["dbt", "lineage", "--project-dir", str(proj), "--dbt-manifest", "nope.json"]
    )
    captured = capsys.readouterr()
    assert rc2 == 1
    assert captured.err.strip() != ""