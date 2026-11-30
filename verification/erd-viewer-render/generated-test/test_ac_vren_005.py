# hotdocs-criterion: sha256:2dd8ff7ccdeeea87ad48e386354a5392312596ae8b1e6a8038feaac17f88bc86
import copy
import xml.etree.ElementTree as ET

import erd_viewer_render  # noqa: F401

ASSET = "static/viewer.js"

ROUTE = [[360, 136], [300, 136], [300, 36], [240, 36]]

POS_A = {"x": 0, "y": 0, "w": 240, "h": 72, "layer": 0}
POS_B = {"x": 360, "y": 100, "w": 240, "h": 72, "layer": 1}


def _col(name, type_, pk=False, fk=False, unique=False):
    return {"name": name, "type": type_, "nullable": not pk, "pk": pk,
            "fk": fk, "unique": unique, "description": "",
            "classification": None}


def _node(id_, name, subject_area, columns):
    return {"id": id_, "name": name, "schema": "core", "database": None,
            "package": "shop", "resource_type": "entity",
            "relation_key": "core." + name, "subject_area": subject_area,
            "tags": [], "owner": None, "description": "",
            "columns": columns, "change": None,
            "dbt": {"sources": [], "models": []}}


NODE_A = _node("a", "orders", "sales", [
    _col("id", "bigint", pk=True),
    _col("b_id", "bigint", fk=True),
    _col("note", "string"),
])
NODE_B = _node("b", "customer", None, [
    _col("id", "bigint", pk=True),
    _col("code", "string", unique=True),
    _col("label", "string"),
])

EDGE = {"id": "e", "source": "a", "target": "b", "name": "fk_e",
        "columns": ["b_id"], "referenced_columns": ["id"],
        "cardinality": "many_to_one", "optional": False, "mode": None,
        "change": None}


def _layout(mode):
    return {"direction": "LR", "column_mode": mode,
            "positions": {"a": dict(POS_A), "b": dict(POS_B)},
            "routes": {"e": copy.deepcopy(ROUTE)},
            "width": 640, "height": 320}


D = {
    "graph": {"nodes": [NODE_A, NODE_B], "edges": [EDGE],
              "subject_areas": ["sales"], "schemas": ["core"],
              "packages": ["shop"]},
    "layouts": {"keys": _layout("keys"), "all": _layout("all"),
                "none": _layout("none")},
}

S0 = {"mode": "keys", "transform": {"scale": 1, "tx": 40, "ty": 40},
      "viewport": {"w": 720, "h": 400}, "highlight": [], "visible": None,
      "fitted": True}
S1 = dict(S0, highlight=["a"])


def test_ac_vren_005(asset_runner):
    run = asset_runner(ASSET)

    edge = run("edgeSvg", [EDGE, ROUTE])
    node_a_hl = run("nodeSvg", [NODE_A, POS_A, "keys", "dmt-highlight"])
    node_b_dim = run("nodeSvg", [NODE_B, POS_B, "keys", "dmt-dim"])

    scene = run("sceneSvg", [D, S1])
    assert scene == (
        "<svg class=\"dmt-viewer\" width=\"720\" height=\"400\">"
        "<g transform=\"translate(40 40) scale(1)\">"
        + edge + node_a_hl + node_b_dim + "</g></svg>"
    )

    only_b = run("sceneSvg", [D, dict(S0, visible=["b"])])
    assert "dmt-edge" not in only_b
    assert only_b.count("dmt-node") == 1

    minimap = run("minimapSvg", [D, S0])
    assert minimap == (
        "<svg class=\"dmt-minimap\" width=\"160\" height=\"120\">"
        "<rect x=\"0\" y=\"0\" width=\"60\" height=\"18\"/>"
        "<rect x=\"90\" y=\"25\" width=\"60\" height=\"18\"/>"
        "<rect class=\"dmt-minimap-view\" x=\"-10\" y=\"-10\" "
        "width=\"180\" height=\"100\"/></svg>"
    )

    node_a_plain = run("nodeSvg", [NODE_A, POS_A, "keys", ""])
    node_b_plain = run("nodeSvg", [NODE_B, POS_B, "keys", ""])
    exported = run("exportSvg", [D, S1])
    assert exported.startswith(
        "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"680\" "
        "height=\"360\" viewBox=\"0 0 680 360\"><style>"
    )
    assert ("<g transform=\"translate(20 20)\">"
            + edge + node_a_plain + node_b_plain) in exported
    assert exported.endswith("</g></svg>")
    ET.fromstring(exported)