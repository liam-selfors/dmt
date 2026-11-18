# hotdocs-criterion: sha256:c5b9d01b589916327468eef9be5f89cf46151fd03a07360b62304ee6dd26478f
import json
import shutil
import subprocess

import pytest

import erd_viewer_interact


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_="bigint", pk=False, fk=False):
    return {
        "name": name,
        "type": type_,
        "nullable": not pk,
        "pk": pk,
        "fk": fk,
        "unique": False,
        "description": "",
        "classification": None,
    }


def _node(name, columns, description=""):
    return {
        "id": "entity.shop." + name,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": description,
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _graph():
    nodes = [
        _node(
            "customer",
            [_column("id", pk=True), _column("email", type_="text")],
            description="people",
        ),
        _node("customer_profile", []),
        _node("orders", [_column("customer_id", fk=True)]),
        _node("region", []),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges = [
        {
            "id": "entity.shop.orders|fk_orders_customer",
            "source": "entity.shop.orders",
            "target": "entity.shop.customer",
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "referenced_columns": ["id"],
            "cardinality": "many_to_one",
            "optional": False,
            "mode": None,
            "change": None,
        }
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_ac_vint_001_search(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")

    script_path = tmp_path / "interact.js"
    script_path.write_text(erd_viewer_interact.script(), encoding="utf-8")

    runner = (
        "const fs = require('fs');\n"
        "const vm = require('vm');\n"
        "vm.runInThisContext(fs.readFileSync(" + json.dumps(str(script_path)) + ", 'utf8'));\n"
        "const graph = " + json.dumps(_graph()) + ";\n"
        "const q = globalThis.DMT.query;\n"
        "const out = [\n"
        "  q.search(graph, 'customer'),\n"
        "  q.search(graph, 'EMAIL'),\n"
        "  q.search(graph, 'people'),\n"
        "  q.search(graph, '  '),\n"
        "];\n"
        "process.stdout.write(JSON.stringify(out));\n"
    )
    runner_path = tmp_path / "runner.js"
    runner_path.write_text(runner, encoding="utf-8")

    proc = subprocess.run(
        [node, str(runner_path)],
        capture_output=True,
        text=True,
        cwd=str(tmp_path),
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    first, second, third, fourth = json.loads(proc.stdout)

    # First: customer (100), customer_profile (80), orders (40, column match)
    assert [field(r, "id") for r in first] == [
        "entity.shop.customer",
        "entity.shop.customer_profile",
        "entity.shop.orders",
    ]
    assert [field(r, "score") for r in first] == [100, 80, 40]
    assert field(first[2], "match") == "column"
    assert field(first[2], "column") == "customer_id"

    # Second: case-insensitive column match on customer.email
    assert [field(r, "id") for r in second] == ["entity.shop.customer"]
    assert field(second[0], "match") == "column"
    assert field(second[0], "column") == "email"
    assert field(second[0], "score") == 40

    # Third: description match
    assert [field(r, "id") for r in third] == ["entity.shop.customer"]
    assert field(third[0], "score") == 20

    # Fourth: whitespace-only text trims to empty
    assert fourth == []