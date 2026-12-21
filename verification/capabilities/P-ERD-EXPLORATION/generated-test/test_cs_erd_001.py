# hotdocs-criterion: sha256:16378ca3f7b2a1e6fe1bf7dfaf65dd1f95ea0a159e4ec94c19b3e9af644cfef5
"""CS-ERD-001: `dmt docs generate` writes target/docs/index.html whose embedded
graph data has 3 nodes, 2 edges and a position for every node."""

import json
import re
from pathlib import Path

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('customer')\"\n"
        "  - name: order_item\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('orders')\"\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n",
        encoding="utf-8",
    )
    return project_dir


def _embedded_data(html):
    match = re.search(
        r'<script[^>]*id="dmt-data"[^>]*>(.*?)</script>', html, re.DOTALL
    )
    assert match is not None, "index.html embeds no #dmt-data script"
    return json.loads(match.group(1))


def test_cs_erd_001_docs_generate_embeds_graph_with_positions(tmp_path):
    project = _write_project(tmp_path / "shop")

    rc = docs_task.main(
        [
            "docs",
            "generate",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    assert rc == 0

    index = project / "target" / "docs" / "index.html"
    assert index.is_file(), "target/docs/index.html was not written"

    data = _embedded_data(index.read_text(encoding="utf-8"))
    graph = field(data, "graph")
    nodes = field(graph, "nodes")
    edges = field(graph, "edges")

    assert len(nodes) == 3
    assert len(edges) == 2

    node_ids = {field(n, "id") for n in nodes}
    assert len(node_ids) == 3

    layouts = field(data, "layouts")
    for mode in ("keys", "all", "none"):
        layout = field(layouts, mode)
        positions = field(layout, "positions")
        for node_id in node_ids:
            assert node_id in positions, (
                "layout " + mode + " has no position for " + node_id
            )
            pos = positions[node_id]
            for key in ("x", "y", "w", "h"):
                assert isinstance(field(pos, key), (int, float))