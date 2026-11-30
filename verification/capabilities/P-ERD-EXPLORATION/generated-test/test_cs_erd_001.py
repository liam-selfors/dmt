# hotdocs-criterion: sha256:29980eff9a99a45bd92527d3fd1d68cff3e91ff41d5267f75e9e0175eb75ebc4
"""CS-ERD-001: "dmt docs generate" writes target/docs/index.html whose
embedded graph data has 3 nodes, 2 edges and a position for every node."""

import json
import re
from pathlib import Path

import dbt_importer
import docs_server
import docs_site
import docs_task
import erd_exporters
import erd_graph
import erd_layout
import erd_viewer_interact
import erd_viewer_render


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n",
        encoding="utf-8",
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
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: \"A shop customer\"\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "        nullable: false\n"
        "  - name: product\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: price\n"
        "        type: \"decimal(12,2)\"\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('customer')\"\n"
        "      - name: product_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('product')\"\n"
        "      - name: ordered_at\n"
        "        type: timestamp_tz\n",
        encoding="utf-8",
    )


def embedded_data(html):
    match = re.search(
        r'<script\b[^>]*\bid="dmt-data"[^>]*>(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert match is not None, "index.html has no <script id=\"dmt-data\"> block"
    opening = html[match.start():match.start(1)]
    assert 'type="application/json"' in opening
    return json.loads(match.group(1))


def test_cs_erd_001_docs_generate_embeds_graph_with_positions(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(project_dir)

    code = docs_task.main(
        [
            "docs",
            "generate",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, "exit " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    index = project_dir / "target" / "docs" / "index.html"
    assert index.is_file(), "target/docs/index.html was not written"

    data = embedded_data(index.read_text(encoding="utf-8"))
    graph = data["graph"]
    nodes = graph["nodes"]
    edges = graph["edges"]

    assert len(nodes) == 3
    assert len(edges) == 2

    node_ids = {n["id"] for n in nodes}
    assert len(node_ids) == 3
    assert {n["name"] for n in nodes} == {"customer", "product", "orders"}

    layouts = data["layouts"]
    assert set(layouts) >= {"keys", "all", "none"}
    for mode in ("keys", "all", "none"):
        positions = layouts[mode]["positions"]
        for node_id in node_ids:
            assert node_id in positions, (
                "layout " + repr(mode) + " has no position for " + repr(node_id)
            )
            pos = positions[node_id]
            for key in ("x", "y", "w", "h"):
                assert key in pos, repr(mode) + " position of " + repr(node_id) + " lacks " + repr(key)
                assert isinstance(pos[key], (int, float))