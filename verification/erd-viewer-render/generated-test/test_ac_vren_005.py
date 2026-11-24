# hotdocs-criterion: sha256:9b8e184589c607be4bfad85e513b7859fe3a086a73cea5feba937288cf77d115
import copy
import xml.etree.ElementTree as ET

import pytest

import erd_viewer_render


ASSET = "static/viewer.js"


def _node(node_id, area):
    return {
        "id": node_id,
        "name": node_id,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + node_id,
        "subject_area": area,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False, "pk": True,
             "fk": False, "unique": False, "description": "",
             "classification": None},
            {"name": "other_id", "type": "bigint", "nullable": False,
             "pk": False, "fk": True, "unique": False, "description": "",
             "classification": None},
            {"name": "note", "type": "text", "nullable": True, "pk": False,
             "fk": False, "unique": False, "description": "",
             "classification": None},
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


EDGE = {
    "id": "e",
    "source": "a",
    "target": "b",
    "name": "e",
    "columns": ["other_id"],
    "referenced_columns": ["id"],
    "cardinality": "many_to_one",
    "optional": False,
    "mode": None,
    "change": None,
}

ROUTE = [[360, 136], [300, 136], [300, 36], [240, 36]]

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


NODE_A = _node("a", "sales")
NODE_B = _node("b", "finance")

D = {
    "graph": {
        "nodes": [NODE_A, NODE_B],
        "edges": [EDGE],
        "subject_areas": ["finance", "sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    },
    "layouts": {"keys": _layout("keys"), "all": _layout("all"),
                "none": _layout("none")},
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
    edge = run("edgeSvg", [EDGE, ROUTE])
    na = run("nodeSvg", [NODE_A, POS_A, "keys", "dmt-highlight"])
    nb = run("nodeSvg", [NODE_B, POS_B, "keys", "dmt-dim"])
    expected = (
        "<svg class=\"dmt-viewer\" width=\"720\" height=\"400\">"
        "<g transform=\"translate(40 40) scale(1)\">"
        + edge + na + nb + "</g></svg>"
    )
    assert run("sceneSvg", [D, _s1()]) == expected


def test_scene_svg_visible_filter(run):
    s = copy.deepcopy(S0)
    s["visible"] = ["b"]
    out = run("sceneSvg", [D, s])
    assert "dmt-edge" not in out
    assert out.count("dmt-node") == 1


def test_minimap_svg(run):
    expected = (
        "<svg class=\"dmt-minimap\" width=\"160\" height=\"120\">"
        "<rect x=\"0\" y=\"0\" width=\"60\" height=\"18\"/>"
        "<rect x=\"90\" y=\"25\" width=\"60\" height=\"18\"/>"
        "<rect class=\"dmt-minimap-view\" x=\"-10\" y=\"-10\" "
        "width=\"180\" height=\"100\"/></svg>"
    )
    assert run("minimapSvg", [D, S0]) == expected


def test_export_svg(run):
    edge = run("edgeSvg", [EDGE, ROUTE])
    na = run("nodeSvg", [NODE_A, POS_A, "keys", ""])
    nb = run("nodeSvg", [NODE_B, POS_B, "keys", ""])
    out = run("exportSvg", [D, _s1()])
    assert out.startswith(
        "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"680\" "
        "height=\"360\" viewBox=\"0 0 680 360\"><style>"
    )
    assert ("<g transform=\"translate(20 20)\">" + edge + na + nb) in out
    assert out.endswith("</g></svg>")
    ET.fromstring(out)