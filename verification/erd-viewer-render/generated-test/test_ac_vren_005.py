# hotdocs-criterion: sha256:8a570c4ca429248a959be5675e7498b26d9be5f55dd079a1320969d87b00493b
"""AC-VREN-005: sceneSvg, minimapSvg and exportSvg return exactly the documented markup."""

import copy
import xml.etree.ElementTree as ET

import pytest

import erd_viewer_render  # noqa: F401  (component under test; asset reached via asset_runner)


ASSET = "static/viewer.js"

ROUTE = [[360, 136], [300, 136], [300, 36], [240, 36]]

POS_A = {"x": 0, "y": 0, "w": 240, "h": 72, "layer": 0}
POS_B = {"x": 360, "y": 100, "w": 240, "h": 72, "layer": 1}


def _column(name, typ, pk=False, fk=False, unique=False):
    return {
        "name": name,
        "type": typ,
        "nullable": not pk,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": None,
    }


def _node(node_id, name, columns, area):
    return {
        "id": node_id,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": area,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _layout(mode):
    return {
        "direction": "LR",
        "column_mode": mode,
        "positions": {"a": dict(POS_A), "b": dict(POS_B)},
        "routes": {"e": copy.deepcopy(ROUTE)},
        "width": 640,
        "height": 320,
    }


EDGE = {
    "id": "e",
    "source": "a",
    "target": "b",
    "name": "fk_a_b",
    "columns": ["b_id"],
    "referenced_columns": ["id"],
    "cardinality": "many_to_one",
    "optional": False,
    "mode": None,
    "change": None,
}

NODE_A = _node(
    "a",
    "orders",
    [
        _column("id", "bigint", pk=True),
        _column("b_id", "bigint", fk=True),
        _column("note", "string"),
    ],
    "sales",
)
NODE_B = _node(
    "b",
    "customers",
    [
        _column("id", "bigint", pk=True),
        _column("email", "string", unique=True),
        _column("name", "string"),
    ],
    "crm",
)

D = {
    "graph": {
        "nodes": [NODE_A, NODE_B],
        "edges": [EDGE],
        "subject_areas": ["crm", "sales"],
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
    "fitted": True,
}


def _with(state, **changes):
    new = copy.deepcopy(state)
    new.update(copy.deepcopy(changes))
    return new


S1 = _with(S0, highlight=["a"])
S2 = _with(S0, transform={"scale": 1, "tx": 0, "ty": 80}, viewport={"w": 640, "h": 480})


@pytest.fixture
def run(asset_runner):
    return asset_runner(ASSET)


def test_scene_svg_with_highlight(run):
    edge = run("edgeSvg", [EDGE, ROUTE])
    node_a = run("nodeSvg", [NODE_A, POS_A, "keys", "dmt-highlight"])
    node_b = run("nodeSvg", [NODE_B, POS_B, "keys", "dmt-dim"])
    expected = (
        '<svg class="dmt-viewer" width="720" height="400">'
        '<g transform="translate(40 40) scale(1)">'
        + edge
        + node_a
        + node_b
        + "</g></svg>"
    )
    assert run("sceneSvg", [D, S1]) == expected


def test_scene_svg_visible_filter_drops_edge(run):
    out = run("sceneSvg", [D, _with(S0, visible=["b"])])
    assert "dmt-edge" not in out
    assert out.count("dmt-node") == 1


def test_minimap_svg(run):
    expected = (
        '<svg class="dmt-minimap" width="160" height="120">'
        '<rect x="0" y="20" width="60" height="18"/>'
        '<rect x="90" y="45" width="60" height="18"/>'
        '<rect class="dmt-minimap-view" x="0" y="0" width="160" height="120"/>'
        "</svg>"
    )
    assert run("minimapSvg", [D, S2]) == expected


def test_export_svg(run):
    edge = run("edgeSvg", [EDGE, ROUTE])
    node_a = run("nodeSvg", [NODE_A, POS_A, "keys", ""])
    node_b = run("nodeSvg", [NODE_B, POS_B, "keys", ""])
    out = run("exportSvg", [D, S1])
    assert out.startswith(
        '<svg xmlns="http://www.w3.org/2000/svg" width="680" height="360" '
        'viewBox="0 0 680 360"><style>'
    )
    assert ('<g transform="translate(20 20)">' + edge + node_a + node_b) in out
    assert out.endswith("</g></svg>")
    ET.fromstring(out)