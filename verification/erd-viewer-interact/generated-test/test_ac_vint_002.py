# hotdocs-criterion: sha256:da95fabaee6d941850406dd35102457b1569a164afcb357a7145b1aa60eb618d
import json
import shutil
import subprocess

import pytest

import erd_viewer_interact


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(name):
    return {
        "id": name,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": [
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "pk": True,
                "fk": False,
                "unique": False,
                "description": "",
                "classification": None,
            }
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(source, target):
    name = "fk_" + source + "_" + target
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": [target + "_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def make_graph():
    names = sorted(["line", "orders", "customer", "region", "z"])
    edges = [
        make_edge("line", "orders"),
        make_edge("orders", "customer"),
        make_edge("customer", "region"),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": [make_node(n) for n in names],
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


DRIVER = (
    "const fs = require('fs');\n"
    "const vm = require('vm');\n"
    "const code = fs.readFileSync(process.argv[2], 'utf8');\n"
    "const graph = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));\n"
    "vm.runInThisContext(code);\n"
    "const q = globalThis.DMT.query;\n"
    "const out = {\n"
    "  neighborhood: q.neighborhood(graph, ['orders'], 1),\n"
    "  path: q.shortestPath(graph, 'line', 'region'),\n"
    "  unreachable: q.shortestPath(graph, 'line', 'z'),\n"
    "  same: q.shortestPath(graph, 'z', 'z'),\n"
    "};\n"
    "process.stdout.write(JSON.stringify(out));\n"
)


def test_ac_vint_002_neighborhood_and_shortest_path(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")

    script_path = tmp_path / "interact.js"
    script_path.write_text(erd_viewer_interact.script(), encoding="utf-8")
    graph_path = tmp_path / "graph.json"
    graph_path.write_text(json.dumps(make_graph()), encoding="utf-8")
    driver_path = tmp_path / "driver.js"
    driver_path.write_text(DRIVER, encoding="utf-8")

    proc = subprocess.run(
        [node, str(driver_path), str(script_path), str(graph_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)

    assert list(field(result, "neighborhood")) == ["customer", "line", "orders"]
    assert list(field(result, "path")) == ["line", "orders", "customer", "region"]
    assert list(field(result, "unreachable")) == []
    assert list(field(result, "same")) == ["z"]