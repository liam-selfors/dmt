# hotdocs-criterion: sha256:57f53b8ac1fe30e52065e8d23ea98c6bf4990a2c7d122d0f5125ac488f23eb59
import json
import os

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = "name: shop\nconfig-version: 1\n"

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "      - name: email\n"
    "        type: string\n"
    "    primary_key: [customer_id]\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "    primary_key: [order_id]\n"
    "    foreign_keys:\n"
    "      - name: fk_orders_customer\n"
    "        columns: [customer_id]\n"
    "        references: \"ref('customer')\"\n"
)


def _profiles_yml(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
        "      threads: 1\n"
    )


def _dbt_manifest():
    source_id = "source.jaffle.raw.customer"
    model_id = "model.jaffle.stg_customer"
    return {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            "project_name": "jaffle",
        },
        "nodes": {
            model_id: {
                "unique_id": model_id,
                "resource_type": "model",
                "package_name": "jaffle",
                "database": "dev",
                "schema": "main",
                "name": "stg_customer",
                "alias": "stg_customer",
                "config": {"materialized": "view"},
                "depends_on": {"nodes": [source_id], "macros": []},
            }
        },
        "sources": {
            source_id: {
                "unique_id": source_id,
                "resource_type": "source",
                "package_name": "jaffle",
                "database": "dev",
                "schema": "main",
                "name": "customer",
                "identifier": "customer",
                "source_name": "raw",
            }
        },
    }


def test_ac_doct_008_dbt_links_in_graph(tmp_path, monkeypatch):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(_profiles_yml(str(project / "dev.duckdb")))
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML)

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(_dbt_manifest()))

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(project)

    rc = docs_task.main([
        "docs", "generate",
        "--project-dir", str(project),
        "--profiles-dir", str(project),
        "--dbt-manifest", str(manifest_path),
    ])
    assert rc == 0

    graph_path = project / "target" / "docs" / "graph.json"
    assert graph_path.is_file()
    data = json.loads(graph_path.read_text())
    graph = data["graph"]
    nodes = {n["id"]: n for n in graph["nodes"]}

    assert "entity.shop.customer" in nodes
    assert "entity.shop.orders" in nodes
    assert nodes["entity.shop.customer"]["dbt"] == {
        "sources": ["source.jaffle.raw.customer"],
        "models": ["model.jaffle.stg_customer"],
    }
    assert nodes["entity.shop.orders"]["dbt"] == {"sources": [], "models": []}