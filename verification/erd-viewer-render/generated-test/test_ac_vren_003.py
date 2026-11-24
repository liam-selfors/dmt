# hotdocs-criterion: sha256:11981eab5e4ed40d43ee9635700bad56650eabc79dd7665a178d42daf30901bf
import copy

import erd_viewer_render


ASSET = "static/viewer.js"

NODE = {
    "id": "e.s.a<b",
    "name": "a<b",
    "subject_area": None,
    "change": "added",
    "columns": [
        {"name": "id", "type": "bigint", "pk": True, "fk": False, "unique": False},
        {"name": "x", "type": "int", "pk": False, "fk": True, "unique": False},
        {"name": "n", "type": "text", "pk": False, "fk": False, "unique": False},
    ],
}

POS = {"x": 10, "y": 20, "w": 240, "h": 90}

EDGE = {"id": "e1", "cardinality": "many_to_one", "optional": True, "change": None}

ROUTE = [[360, 55], [300, 55], [300, 36], [240, 36]]


def test_node_svg_keys_mode_with_dim_class(asset_runner):
    run = asset_runner(ASSET)
    result = run("nodeSvg", [copy.deepcopy(NODE), dict(POS), "keys", "dmt-dim"])
    expected = (
        "<g class=\"dmt-node chg-added dmt-dim\" data-id=\"e.s.a&lt;b\" "
        "transform=\"translate(10 20)\">"
        "<rect width=\"240\" height=\"90\" fill=\"#ffffff\"/>"
        "<text class=\"dmt-title\" x=\"8\" y=\"20\">a&lt;b</text>"
        "<text class=\"dmt-col\" x=\"8\" y=\"42\">\U0001F511 id bigint</text>"
        "<text class=\"dmt-col\" x=\"8\" y=\"60\">\U0001F517 x int</text>"
        "</g>"
    )
    assert result == expected


def test_node_svg_all_mode_without_cls(asset_runner):
    run = asset_runner(ASSET)
    result = run("nodeSvg", [copy.deepcopy(NODE), dict(POS), "all", ""])
    assert isinstance(result, str)
    assert result.endswith(
        "<text class=\"dmt-col\" x=\"8\" y=\"78\">n text</text></g>"
    )
    assert result.startswith("<g class=\"dmt-node chg-added\" ")


def test_node_svg_no_change_none_mode(asset_runner):
    run = asset_runner(ASSET)
    node = copy.deepcopy(NODE)
    node["change"] = None
    result = run("nodeSvg", [node, dict(POS), "none", ""])
    assert isinstance(result, str)
    assert result.startswith("<g class=\"dmt-node\" ")
    assert "dmt-col" not in result


def test_edge_svg_many_to_one_optional(asset_runner):
    run = asset_runner(ASSET)
    result = run("edgeSvg", [dict(EDGE), copy.deepcopy(ROUTE)])
    expected = (
        "<g class=\"dmt-edge\" data-id=\"e1\">"
        "<path d=\"M 360 55 L 300 55 L 300 36 L 240 36\"/>"
        "<path class=\"dmt-marker\" d=\"M 348 55 L 360 61 M 348 55 L 360 55 "
        "M 348 55 L 360 49\"/>"
        "<path class=\"dmt-marker\" d=\"M 248 30 L 248 42 M 264 36 "
        "A 4 4 0 1 0 256 36 A 4 4 0 1 0 264 36\"/>"
        "</g>"
    )
    assert result == expected


def test_edge_svg_one_to_one_source_marker(asset_runner):
    run = asset_runner(ASSET)
    edge = dict(EDGE)
    edge["cardinality"] = "one_to_one"
    result = run("edgeSvg", [edge, copy.deepcopy(ROUTE)])
    assert isinstance(result, str)
    marker = "<path class=\"dmt-marker\" d=\""
    start = result.index(marker) + len(marker)
    end = result.index("\"", start)
    assert result[start:end] == "M 352 61 L 352 49"