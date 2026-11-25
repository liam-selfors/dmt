# hotdocs-criterion: sha256:dfc3cb606bc66dbf8426118bd26385a0679e5a4fd2db4daba2527524e4c85dd9
import json
import os
import re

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


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(d):
    write(os.path.join(d, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    db_path = os.path.join(d, "dev.duckdb")
    write(
        os.path.join(d, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    write(
        os.path.join(d, "models", "shop.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customers\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('customers')\"\n"
        "  - name: order_items\n"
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
    )


def run(argv, d, capsys):
    code = docs_task.main(list(argv) + ["--project-dir", d, "--profiles-dir", d])
    out = capsys.readouterr()
    return code, out.out + out.err


def test_cs_erd_001_docs_generate_embeds_graph(tmp_path, capsys):
    d = str(tmp_path / "proj")
    os.makedirs(d)
    make_project(d)

    code, output = run(["docs", "generate"], d, capsys)
    assert code == 0, output

    index = os.path.join(d, "target", "docs", "index.html")
    assert os.path.isfile(index), output

    with open(index, encoding="utf-8") as fh:
        html_text = fh.read()

    m = re.search(
        r'<script[^>]*id="dmt-data"[^>]*>(.*?)</script>', html_text, re.S
    )
    assert m is not None, "no embedded dmt-data script"
    data = json.loads(m.group(1))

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
        lay = field(layouts, mode)
        positions = field(lay, "positions")
        for nid in node_ids:
            assert nid in positions, (mode, nid)
            pos = positions[nid]
            for k in ("x", "y", "w", "h"):
                assert isinstance(field(pos, k), (int, float)), (mode, nid, k)