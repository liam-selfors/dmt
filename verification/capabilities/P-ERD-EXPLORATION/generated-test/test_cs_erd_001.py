# hotdocs-criterion: sha256:7695fe81f29bb2a618ef985e62dee2ef2f042d33f9281db407f3309fe16d2b44
import html
import json
import re
from pathlib import Path

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    description: A customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "  - name: orders\n"
    "    description: An order\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
    "      - name: total\n"
    "        type: \"decimal(12,2)\"\n"
    "  - name: order_item\n"
    "    description: A line of an order\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('orders')\"\n"
    "      - name: quantity\n"
    "        type: integer\n"
)


def write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir.resolve() / "dev.duckdb")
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
    (models / "shop.yml").write_text(MODEL_YML, encoding="utf-8")


def extract_data(index_text):
    match = re.search(
        r'<script[^>]*id="dmt-data"[^>]*>(.*?)</script>', index_text, re.DOTALL
    )
    assert match is not None, "index.html does not embed #dmt-data"
    raw = match.group(1).strip()
    try:
        return json.loads(raw)
    except ValueError:
        return json.loads(html.unescape(raw))


def test_cs_erd_001_docs_generate_embeds_graph_with_positions(tmp_path):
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
    assert code == 0

    index = project_dir / "target" / "docs" / "index.html"
    assert index.is_file()

    data = extract_data(index.read_text(encoding="utf-8"))
    graph = field(data, "graph")
    nodes = field(graph, "nodes")
    edges = field(graph, "edges")
    assert len(nodes) == 3
    assert len(edges) == 2

    node_ids = {field(n, "id") for n in nodes}
    assert len(node_ids) == 3

    layouts = field(data, "layouts")
    assert layouts, "no layouts embedded"
    for mode in ("keys", "all", "none"):
        layout = field(layouts, mode)
        positions = field(layout, "positions")
        for node_id in node_ids:
            assert node_id in positions, (mode, node_id)
            pos = positions[node_id]
            assert "x" in pos and "y" in pos
            assert isinstance(pos["x"], int) and isinstance(pos["y"], int)