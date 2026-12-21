# hotdocs-criterion: sha256:c4cd99ed76f2528b14b2d8bad18e68836847bf60caeced55c12a1da8e6093df9
import json
from pathlib import Path

import docs_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: dev.duckdb\n"
    "      schema: main\n"
)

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


def _dbt_manifest():
    source_id = "source.jaffle.raw.customer"
    model_id = "model.jaffle.stg_customer"
    return {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            "dbt_version": "1.8.0",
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
        "exposures": {},
        "metrics": {},
        "macros": {},
        "parent_map": {model_id: [source_id], source_id: []},
        "child_map": {source_id: [model_id], model_id: []},
    }


def test_docs_generate_links_dbt_sources_and_models(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models").mkdir()
    (project / "models" / "shop.yml").write_text(MODEL_YML)

    dbt_path = tmp_path / "manifest.json"
    dbt_path.write_text(json.dumps(_dbt_manifest(), indent=2))

    monkeypatch.chdir(project)

    rc = docs_task.main(
        ["docs", "generate", "--project-dir", str(project), "--dbt-manifest", str(dbt_path)]
    )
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