# hotdocs-criterion: sha256:44d9a818fb191b7755a622719e54a6121fdcedd3b8794b920fd57e82b1d86896
"""AC-VINT-005: detailHtml escapes every text value and includes its sections.

Given a node named "<script>" with a column described "&" and an outgoing
edge in mode "test", in a graph with its target
When detailHtml(node, graph) is called
Then the result contains "&lt;script&gt;", contains "References" and "test",
contains a <table>, and does not contain "<script>"
"""

import json
import shutil
import subprocess

import pytest

import erd_viewer_interact


def _column(name, type_, nullable, pk, fk, unique, description, classification):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": description,
        "classification": classification,
    }


def _node(node_id, name, columns):
    return {
        "id": node_id,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _build_graph():
    source_id = "entity.shop.evil"
    target_id = "entity.shop.customer"
    source = _node(
        source_id,
        "<script>",
        [
            _column("id", "bigint", False, True, False, False, "&", None),
            _column("customer_id", "bigint", False, False, True, False, "", None),
        ],
    )
    target = _node(
        target_id,
        "customer",
        [_column("id", "bigint", False, True, False, False, "", None)],
    )
    edge = {
        "id": source_id + "|fk_evil_customer",
        "source": source_id,
        "target": target_id,
        "name": "fk_evil_customer",
        "columns": ["customer_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": "test",
        "change": None,
    }
    graph = {
        "nodes": sorted([source, target], key=lambda n: n["id"]),
        "edges": [edge],
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }
    return graph, source_id


def _run_detail_html(tmp_path, graph, node_id):
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node is required to evaluate the explorer JavaScript")

    js = erd_viewer_interact.script()
    assert isinstance(js, str) and js

    # A JSON text encoded again as JSON is a valid JavaScript string literal.
    graph_literal = json.dumps(json.dumps(graph))
    id_literal = json.dumps(node_id)

    harness = (
        "\n;(function () {\n"
        "  var graph = JSON.parse(" + graph_literal + ");\n"
        "  var id = " + id_literal + ";\n"
        "  var node = graph.nodes.filter(function (n) { return n.id === id; })[0];\n"
        "  var html = globalThis.DMT.query.detailHtml(node, graph);\n"
        "  process.stdout.write(JSON.stringify({html: String(html)}));\n"
        "})();\n"
    )

    script_path = tmp_path / "run_detail.js"
    script_path.write_text(js + harness, encoding="utf-8")

    proc = subprocess.run(
        [node_bin, str(script_path)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(tmp_path),
    )
    assert proc.returncode == 0, "node failed:\nstdout:\n" + proc.stdout + "\nstderr:\n" + proc.stderr
    return json.loads(proc.stdout)["html"]


def test_ac_vint_005_detail_html_escapes_and_has_sections(tmp_path):
    graph, node_id = _build_graph()

    html = _run_detail_html(tmp_path, graph, node_id)

    assert "&lt;script&gt;" in html, html
    assert "References" in html, html
    assert "test" in html, html
    assert "<table" in html, html
    assert "<script>" not in html, html