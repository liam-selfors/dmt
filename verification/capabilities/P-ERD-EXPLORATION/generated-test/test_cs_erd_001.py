# hotdocs-criterion: sha256:3a7316be4391590c208b4b99d6ccdf0fdcc95b9c25d045dbce47ce857c3a030d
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


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    description: A shop customer\n"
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
    "      - name: title\n"
    "        type: string\n"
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
    "        references: \"ref('product')\"\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def make_project(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str((root / "dev.duckdb").resolve())
    (root / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    models = root / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML)
    return root


def extract_data(html):
    m = re.search(
        r'<script[^>]*id="dmt-data"[^>]*>(.*?)</script>', html, re.DOTALL
    )
    assert m is not None, "index.html embeds no #dmt-data script"
    return json.loads(m.group(1))


def test_cs_erd_001_docs_generate_embeds_graph_with_layout(tmp_path):
    project = make_project(tmp_path / "shop")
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
    assert index.is_file()

    data = extract_data(index.read_text(encoding="utf-8"))
    graph = field(data, "graph")
    nodes = field(graph, "nodes")
    edges = field(graph, "edges")
    assert len(nodes) == 3
    assert len(edges) == 2

    node_ids = [field(n, "id") for n in nodes]
    assert len(set(node_ids)) == 3

    layouts = field(data, "layouts")
    for mode in ("keys", "all", "none"):
        layout = field(layouts, mode)
        positions = field(layout, "positions")
        for nid in node_ids:
            assert nid in positions, (mode, nid)
            pos = positions[nid]
            assert isinstance(field(pos, "x"), int)
            assert isinstance(field(pos, "y"), int)