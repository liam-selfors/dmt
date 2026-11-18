# hotdocs-criterion: sha256:deb1c707afa469590819b101f939843905504cb7568402b52231b5c4db714ad3
"""AC-VREN-003: nodeSvg and edgeSvg return well-formed, XML-escaped SVG fragments."""

import json
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest

import erd_viewer_render


SVG_NS = "http://www.w3.org/2000/svg"

EDGE_ID = "entity.shop.a_lt_b|fk_x"

NODE = {
    "id": "entity.shop.a_lt_b",
    "name": "a<b",
    "schema": "core",
    "database": None,
    "package": "shop",
    "resource_type": "entity",
    "relation_key": "core.a<b",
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
        },
        {
            "name": "x",
            "type": "bigint",
            "nullable": False,
            "pk": False,
            "fk": True,
            "unique": False,
            "description": "",
            "classification": None,
        },
    ],
    "change": None,
    "dbt": {"sources": [], "models": []},
}

EDGE = {
    "id": EDGE_ID,
    "source": "entity.shop.a_lt_b",
    "target": "entity.shop.other",
    "name": "fk_x",
    "columns": ["x"],
    "referenced_columns": ["id"],
    "cardinality": "many_to_one",
    "optional": False,
    "mode": None,
    "change": None,
}

ROUTE = [[240, 32], [300, 32], [300, 120], [360, 120]]

RUNNER_JS = (
    "const fs = require('fs');\n"
    "const vm = require('vm');\n"
    "vm.runInThisContext(fs.readFileSync(process.argv[2], 'utf8'));\n"
    "const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));\n"
    "const r = globalThis.DMT.render;\n"
    "const nodeOut = r.nodeSvg(input.node, {x: 0, y: 0, w: 240, h: 72}, 'all');\n"
    "const edgeOut = r.edgeSvg(input.edge, input.route);\n"
    "process.stdout.write(JSON.stringify({node: nodeOut, edge: edgeOut}));\n"
)


def _wrap(fragment):
    return '<svg xmlns="http://www.w3.org/2000/svg">' + fragment + "</svg>"


def _class_list(elem):
    return (elem.get("class") or "").split()


@pytest.fixture
def rendered(tmp_path):
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node is not installed")

    script_path = tmp_path / "viewer.js"
    script_path.write_text(erd_viewer_render.script(), encoding="utf-8")
    input_path = tmp_path / "input.json"
    input_path.write_text(
        json.dumps({"node": NODE, "edge": EDGE, "route": ROUTE}), encoding="utf-8"
    )
    runner_path = tmp_path / "runner.js"
    runner_path.write_text(RUNNER_JS, encoding="utf-8")

    proc = subprocess.run(
        [node_bin, str(runner_path), str(script_path), str(input_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        cwd=str(tmp_path),
    )
    assert proc.returncode == 0, "node failed:\n" + proc.stderr
    out = json.loads(proc.stdout)
    assert isinstance(out["node"], str)
    assert isinstance(out["edge"], str)
    return out


def test_node_svg_parses_and_escapes_name(rendered):
    node_src = rendered["node"]

    # The name is escaped in the source.
    assert "a&lt;b" in node_src
    assert "a<b" not in node_src

    root = ET.fromstring(_wrap(node_src))
    groups = [
        g for g in root.iter("{" + SVG_NS + "}g") if "dmt-node" in _class_list(g)
    ]
    assert groups, "no <g class=\"dmt-node\"> in nodeSvg output"
    group = groups[0]
    assert group.get("data-id") == NODE["id"]

    text = "".join(group.itertext())
    assert "a<b" in text


def test_edge_svg_parses_with_data_id(rendered):
    edge_src = rendered["edge"]
    root = ET.fromstring(_wrap(edge_src))

    groups = [
        g for g in root.iter("{" + SVG_NS + "}g") if "dmt-edge" in _class_list(g)
    ]
    assert groups, "no <g class=\"dmt-edge\"> in edgeSvg output"
    assert groups[0].get("data-id") == EDGE_ID

    paths = list(groups[0].iter("{" + SVG_NS + "}path"))
    assert paths, "edge group has no <path>"