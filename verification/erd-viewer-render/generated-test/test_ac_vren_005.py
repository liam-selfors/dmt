# hotdocs-criterion: sha256:f03f1d305bf6ba26931bf2d7e9ee014168420d86ab854343ce235f662bb01e7c
import copy
import xml.etree.ElementTree as ET

import pytest

import erd_viewer_render


ASSET = "static/viewer.js"

ROUTE = [[360, 136], [300, 136], [300, 36], [240, 36]]


def _node(node_id, name, subject_area, columns):
    return {
        "id": node_id,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": subject_area,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _col(name, type_, pk=False, fk=False, unique=False):
    return {
        "name": name,
        "type": type_,
        "nullable": not pk,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": None,
    }


EDGE = {
    "id": "e",
    "source": "a",
    "target": "b",
    "cardinality": "many_to_one",
    "optional": False,
    "change": None,
}

POS_A = {"x": 0, "y": 0, "w": 240, "h": 72, "layer": 0}
POS_B = {"x": 360, "y": 100, "w": 240, "h": 72, "layer": 1}


def _layout(mode):
    return {
        "direction": "LR",
        "column_mode": mode,
        "positions": {"a": dict(POS_A), "b": dict(POS_B)},
        "routes": {"e": [list(p) for p in ROUTE]},
        "width": 640,
        "height": 320,
    }


NODE_A = _node(
    "a",
    "alpha",
    "sales",
    [
        _col("id", "bigint", pk=True),
        _col("b_id", "bigint", fk=True),
        _col("note", "text"),
    ],
)
NODE_B = _node(
    "b",
    "beta",
    "finance",
    [
        _col("id", "bigint", pk=True),
        _col("code", "text", unique=True),
        _col("label", "text"),
    ],
)

DATA = {
    "graph": {
        "nodes": [NODE_A, NODE_B],
        "edges": [EDGE],
        "subject_areas": ["finance", "sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    },
    "layouts": {"keys": _layout("keys"), "all": _layout("all"), "none": _layout("none")},
}

S0 = {
    "mode": "keys",
    "transform": {"scale": 1, "tx": 40, "ty": 40},
    "viewport": {"w": 720, "h": 400},
    "highlight": [],
    "visible": None,
}


def _s1():
    s = copy.deepcopy(S0)
    s["highlight"] = ["a"]
    return s


@pytest.fixture
def run(asset_runner):
    return asset_runner(ASSET)


def test_scene_svg_with_highlight(run):
    edge = run("edgeSvg", [copy.deepcopy(EDGE), copy.deepcopy(ROUTE)])
    node_a = run("nodeSvg", [copy.deepcopy(NODE_A), dict(POS_A), "keys", "dmt-highlight"])
    node_b = run("nodeSvg", [copy.deepcopy(NODE_B), dict(POS_B), "keys", "dmt-dim"])
    expected = (
        "<svg class=\"dmt-viewer\" width=\"720\" height=\"400\">"
        "<g transform=\"translate(40 40) scale(1)\">"
        + edge
        + node_a
        + node_b
        + "</g></svg>"
    )
    result = run("sceneSvg", [copy.deepcopy(DATA), _s1()])
    assert result == expected


def test_scene_svg_visible_filter_drops_edge(run):
    state = copy.deepcopy(S0)
    state["visible"] = ["b"]
    result = run("sceneSvg", [copy.deepcopy(DATA), state])
    assert "dmt-edge" not in result
    assert result.count("dmt-node") == 1


def test_minimap_svg(run):
    result = run("minimapSvg", [copy.deepcopy(DATA), copy.deepcopy(S0)])
    assert result == (
        "<svg class=\"dmt-minimap\" width=\"160\" height=\"120\">"
        "<rect x=\"0\" y=\"0\" width=\"60\" height=\"18\"/>"
        "<rect x=\"90\" y=\"25\" width=\"60\" height=\"18\"/>"
        "<rect class=\"dmt-minimap-view\" x=\"-10\" y=\"-10\" width=\"180\" height=\"100\"/>"
        "</svg>"
    )


def test_export_svg(run):
    edge = run("edgeSvg", [copy.deepcopy(EDGE), copy.deepcopy(ROUTE)])
    node_a = run("nodeSvg", [copy.deepcopy(NODE_A), dict(POS_A), "keys", ""])
    node_b = run("nodeSvg", [copy.deepcopy(NODE_B), dict(POS_B), "keys", ""])
    result = run("exportSvg", [copy.deepcopy(DATA), _s1()])
    assert result.startswith(
        "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"680\" height=\"360\" "
        "viewBox=\"0 0 680 360\"><style>"
    )
    assert ("<g transform=\"translate(20 20)\">" + edge + node_a + node_b) in result
    assert result.endswith("</g></svg>")
    ET.fromstring(result)