# hotdocs-criterion: sha256:973f3ba14275cc2fd9203ac7a80fb2a9295cc44b173a37c07547769e9d7a1a3c
import json
import shutil
import subprocess

import pytest

import erd_viewer_interact


def _column(name):
    return {
        "name": name,
        "type": "bigint",
        "nullable": False,
        "pk": True,
        "fk": False,
        "unique": False,
        "description": "",
        "classification": None,
    }


def _node(node_id, schema, tags, change, subject_area):
    return {
        "id": node_id,
        "name": node_id,
        "schema": schema,
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": schema + "." + node_id,
        "subject_area": subject_area,
        "tags": list(tags),
        "owner": None,
        "description": "",
        "columns": [_column("id")],
        "change": change,
        "dbt": {"sources": [], "models": []},
    }


def _graph():
    return {
        "nodes": [
            _node("a", "core", ["x"], None, None),
            _node("b", "sales", ["y"], "added", None),
            _node("c", "core", ["y"], None, "s"),
        ],
        "edges": [],
        "subject_areas": ["s"],
        "schemas": ["core", "sales"],
        "packages": ["shop"],
    }


def test_ac_vint_003_apply_filters(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")

    script_path = tmp_path / "interact.js"
    script_path.write_text(erd_viewer_interact.script(), encoding="utf-8")

    graph_path = tmp_path / "graph.json"
    graph_path.write_text(json.dumps(_graph()), encoding="utf-8")

    filters = [
        {"schemas": ["core"]},
        {"schemas": ["core"], "tags": ["y"]},
        {"changedOnly": True},
        {},
    ]
    filters_path = tmp_path / "filters.json"
    filters_path.write_text(json.dumps(filters), encoding="utf-8")

    runner = (
        "const fs = require('fs');\n"
        "const vm = require('vm');\n"
        "globalThis.DMT = globalThis.DMT || {};\n"
        "vm.runInThisContext(fs.readFileSync("
        + json.dumps(str(script_path))
        + ", 'utf8'));\n"
        "const graph = JSON.parse(fs.readFileSync("
        + json.dumps(str(graph_path))
        + ", 'utf8'));\n"
        "const filters = JSON.parse(fs.readFileSync("
        + json.dumps(str(filters_path))
        + ", 'utf8'));\n"
        "const out = filters.map(function (f) "
        "{ return globalThis.DMT.query.applyFilters(graph, f); });\n"
        "process.stdout.write(JSON.stringify(out));\n"
    )
    runner_path = tmp_path / "runner.js"
    runner_path.write_text(runner, encoding="utf-8")

    proc = subprocess.run(
        [node, str(runner_path)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(tmp_path),
    )
    assert proc.returncode == 0, proc.stderr

    results = json.loads(proc.stdout)
    assert results == [["a", "c"], ["c"], ["b"], ["a", "b", "c"]]