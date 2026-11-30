# hotdocs-criterion: sha256:08fd4b04cc152a0527edf8f2a8f405f830b14ec9b76919916b3516f5c3b2eddf
"""CS-ERD-001: dmt docs generate writes target/docs/index.html whose embedded
graph data has 3 nodes, 2 edges and a position for every node."""

import html
import json
import re

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string(320)\n"
        + "  - name: product\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: title\n"
        + "        type: string\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customer')\"\n"
        + "      - name: product_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('product')\"\n"
    )
    (models_dir / "shop.yml").write_text(model, encoding="utf-8")


def _embedded_data(index_html):
    match = re.search(
        r'<script[^>]*id="dmt-data"[^>]*>(.*?)</script>', index_html, re.DOTALL
    )
    assert match is not None, "index.html has no #dmt-data script"
    text = match.group(1).strip()
    try:
        return json.loads(text)
    except ValueError:
        return json.loads(html.unescape(text))


def test_cs_erd_001_docs_generate_embeds_graph(tmp_path):
    project_dir = tmp_path / "proj"
    _write_project(project_dir)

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

    data = _embedded_data(index.read_text(encoding="utf-8"))
    graph = field(data, "graph")
    nodes = field(graph, "nodes")
    edges = field(graph, "edges")
    assert len(nodes) == 3
    assert len(edges) == 2

    node_ids = {field(n, "id") for n in nodes}
    assert len(node_ids) == 3
    names = {field(n, "name") for n in nodes}
    assert names == {"customer", "product", "orders"}

    layouts = field(data, "layouts")
    assert isinstance(layouts, dict) and layouts
    for mode in ("keys", "all", "none"):
        assert mode in layouts
        positions = field(layouts[mode], "positions")
        for node_id in node_ids:
            assert node_id in positions, (mode, node_id)
            pos = positions[node_id]
            for key in ("x", "y", "w", "h"):
                assert isinstance(field(pos, key), (int, float))