# hotdocs-criterion: sha256:a941ac23fb746a060809e3111e358c7d2ed5b7f46f178415edb943e1bf40bd2d
import json
import os

import interop_task


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def build_project(root):
    project = os.path.join(root, "shop")
    write(
        os.path.join(project, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    write(
        os.path.join(project, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      database: dev\n"
        + "      path: dev.duckdb\n",
    )
    write(
        os.path.join(project, "models", "shop.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        references: ref('customer')\n",
    )
    return project


def build_dbt_manifest(root):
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
            }
        },
        "parent_map": {"source.j.raw.orders": []},
        "child_map": {"source.j.raw.orders": []},
    }
    path = os.path.join(root, "dbt", "manifest.json")
    write(path, json.dumps(manifest, indent=2))
    return path


def test_ac_itask_008_dbt_lineage(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    root = str(tmp_path)
    monkeypatch.chdir(root)
    project = build_project(root)
    dbt_manifest = build_dbt_manifest(root)

    capsys.readouterr()
    rc = interop_task.main(
        ["dbt", "lineage", "--project-dir", project, "--dbt-manifest", dbt_manifest]
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    lines = [line for line in captured.out.splitlines() if line.strip() != ""]
    assert lines == ["orders: 1 source(s), 0 model(s)"], captured.out

    assert not os.path.exists(os.path.join(root, "nope.json"))
    rc2 = interop_task.main(
        ["dbt", "lineage", "--project-dir", project, "--dbt-manifest", "nope.json"]
    )
    captured2 = capsys.readouterr()
    assert rc2 == 1
    assert captured2.err.strip() != ""