# hotdocs-criterion: sha256:b6f0329c7283d8158f8af4749bc9e7e27d76758fda843cc3814435737da52657
import json
from pathlib import Path

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    _write(
        project / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        project / "models" / "shop.yml",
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
        "        references: \"ref('customer')\"\n",
    )
    return project


def _build_dbt_manifest(tmp_path):
    source_id = "source.jaffle.raw.customer"
    model_id = "model.jaffle.stg_customer"
    manifest = {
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
        "parent_map": {model_id: [source_id], source_id: []},
        "child_map": {source_id: [model_id], model_id: []},
    }
    path = tmp_path / "dbt" / "manifest.json"
    _write(path, json.dumps(manifest, indent=2))
    return path


def test_ac_doct_008_dbt_links_in_graph(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _build_project(tmp_path)
    dbt_manifest = _build_dbt_manifest(tmp_path)

    rc = docs_task.main(
        ["docs", "generate", "--project-dir", str(project), "--dbt-manifest", str(dbt_manifest)]
    )
    assert rc == 0

    graph_path = project / "target" / "docs" / "graph.json"
    assert graph_path.is_file()
    data = json.loads(graph_path.read_text(encoding="utf-8"))
    graph = field(data, "graph")
    nodes = {field(n, "id"): n for n in field(graph, "nodes")}

    assert "entity.shop.customer" in nodes
    assert "entity.shop.orders" in nodes
    assert field(nodes["entity.shop.customer"], "dbt") == {
        "sources": ["source.jaffle.raw.customer"],
        "models": ["model.jaffle.stg_customer"],
    }
    assert field(nodes["entity.shop.orders"], "dbt") == {"sources": [], "models": []}