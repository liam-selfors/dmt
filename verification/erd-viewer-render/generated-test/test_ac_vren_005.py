# hotdocs-criterion: sha256:7dae22cc48373fc7cee637a99a2e7848f79be343509c3c04146955915e2e3c0e
import copy
import xml.etree.ElementTree as ET

import erd_viewer_render  # noqa: F401

ASSET = "static/viewer.js"


def _col(name, type_, pk=False, fk=False, unique=False):
    return {"name": name, "type": type_, "nullable": not pk, "pk": pk,
            "fk": fk, "unique": unique, "description": "",
            "classification": None}


def _node(id_, columns, area):
    return {"id": id_, "name": id_, "schema": "core", "database": None,
            "package": "shop", "resource_type": "entity",
            "relation_key": "core." + id_, "subject_area": area, "tags": [],
            "owner": None, "description": "", "columns": columns,
            "change": None, "dbt": {"sources": [], "models": []}}


NODE_A = _node("a", [_col("id", "bigint", pk=True),
                     _col("b_id", "bigint", fk=True),
                     _col("note", "string")], "sales")
NODE_B = _node("b", [_col("id", "bigint", pk=True),
                     _col("code", "string", unique=True),
                     _col("label", "string")], "core")

EDGE = {"id": "e", "source": "a", "target": "b",
        "cardinality": "many_to_one", "optional": False, "change": None}

ROUTE = [[360, 136], [300, 136], [300, 36], [240, 36]]

POS_A = {"x": 0, "y": 0, "w": 240, "h": 72, "layer": 0}
POS_B = {"x": 360, "y": 100, "w": 240, "h": 72, "layer": 1}


def _layout(mode):
    return {"direction": "LR", "column_mode": mode,
            "positions": {"a": dict(POS_A), "b": dict(POS_B)},
            "routes": {"e": [list(p) for p in ROUTE]},
            "width": 640, "height": 320}


D = {"graph": {"nodes": [NODE_A, NODE_B], "edges": [EDGE],
               "subject_areas": ["core", "sales"], "schemas": ["core"],
               "packages": ["shop"]},
     "layouts": {"keys": _layout("keys"), "all": _layout("all"),
                 "none": _layout("none")}}

S0 = {"mode": "keys", "transform": {"scale": 1, "tx": 40, "ty": 40},
      "viewport": {"w": 720, "h": 400}, "highlight": [], "visible": None,
      "fitted": False}


def _s1():
    s = copy.deepcopy(S0)
    s["highlight"] = ["a"]
    return s


def _s2():
    s = copy.deepcopy(S0)
    s["transform"] = {"scale": 1, "tx": 0, "ty": 80}
    s["viewport"] = {"w": 640, "h": 480}
    return s


def test_scene_svg_highlight(asset_runner):
    run = asset_runner(ASSET)
    edge = run("edgeSvg", [EDGE, ROUTE])
    node_a = run("nodeSvg", [NODE_A, POS_A, "keys", "dmt-highlight"])
    node_b = run("nodeSvg", [NODE_B, POS_B, "keys", "dmt-dim"])
    expected = ("<svg class=\"dmt-viewer\" width=\"720\" height=\"400\">"
                "<g transform=\"translate(40 40) scale(1)\">"
                + edge + node_a + node_b + "</g></svg>")
    assert run("sceneSvg", [D, _s1()]) == expected


def test_scene_svg_visible_filter(asset_runner):
    run = asset_runner(ASSET)
    s = copy.deepcopy(S0)
    s["visible"] = ["b"]
    out = run("sceneSvg", [D, s])
    assert "dmt-edge" not in out
    assert out.count("dmt-node") == 1


def test_minimap_svg(asset_runner):
    run = asset_runner(ASSET)
    expected = ("<svg class=\"dmt-minimap\" width=\"160\" height=\"120\">"
                "<rect x=\"0\" y=\"20\" width=\"60\" height=\"18\"/>"
                "<rect x=\"90\" y=\"45\" width=\"60\" height=\"18\"/>"
                "<rect class=\"dmt-minimap-view\" x=\"0\" y=\"0\" "
                "width=\"160\" height=\"120\"/></svg>")
    assert run("minimapSvg", [D, _s2()]) == expected


def test_export_svg(asset_runner):
    run = asset_runner(ASSET)
    edge = run("edgeSvg", [EDGE, ROUTE])
    node_a = run("nodeSvg", [NODE_A, POS_A, "keys", ""])
    node_b = run("nodeSvg", [NODE_B, POS_B, "keys", ""])
    out = run("exportSvg", [D, _s1()])
    assert out.startswith(
        "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"680\" "
        "height=\"360\" viewBox=\"0 0 680 360\"><style>")
    assert ("<g transform=\"translate(20 20)\">" + edge + node_a + node_b) in out
    assert out.endswith("</g></svg>")
    ET.fromstring(out)