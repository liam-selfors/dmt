# hotdocs-criterion: sha256:654c44789f5f07009cf06a12143a847fabbb96a91eeeedf8748aca78a406284b
import re
import copy

import erd_viewer_render


ASSET = "static/viewer.js"


def make_node():
    return {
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


def make_pos():
    return {"x": 10, "y": 20, "w": 240, "h": 90}


def make_edge():
    return {"id": "e1", "cardinality": "many_to_one", "optional": True, "change": None}


def make_route():
    return [[360, 55], [300, 55], [300, 36], [240, 36]]


def test_ac_vren_003_node_svg_keys_with_dim(asset_runner):
    run = asset_runner(ASSET)
    result = run("nodeSvg", [make_node(), make_pos(), "keys", "dmt-dim"])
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


def test_ac_vren_003_node_svg_all_no_cls(asset_runner):
    run = asset_runner(ASSET)
    result = run("nodeSvg", [make_node(), make_pos(), "all", ""])
    assert isinstance(result, str)
    assert result.endswith("<text class=\"dmt-col\" x=\"8\" y=\"78\">n text</text></g>")
    assert result.startswith("<g class=\"dmt-node chg-added\" ")


def test_ac_vren_003_node_svg_none_no_change(asset_runner):
    run = asset_runner(ASSET)
    node = make_node()
    node["change"] = None
    result = run("nodeSvg", [node, make_pos(), "none", ""])
    assert isinstance(result, str)
    assert result.startswith("<g class=\"dmt-node\" ")
    assert "dmt-col" not in result


def test_ac_vren_003_edge_svg(asset_runner):
    run = asset_runner(ASSET)
    result = run("edgeSvg", [make_edge(), make_route()])
    expected = (
        "<g class=\"dmt-edge\" data-id=\"e1\">"
        "<path d=\"M 360 55 L 300 55 L 300 36 L 240 36\"/>"
        "<path class=\"dmt-marker\" d=\"M 348 55 L 360 61 M 348 55 L 360 55 M 348 55 L 360 49\"/>"
        "<path class=\"dmt-marker\" d=\"M 248 30 L 248 42 M 264 36 A 4 4 0 1 0 256 36 A 4 4 0 1 0 264 36\"/>"
        "</g>"
    )
    assert result == expected


def test_ac_vren_003_edge_svg_one_to_one_source_marker(asset_runner):
    run = asset_runner(ASSET)
    edge = copy.deepcopy(make_edge())
    edge["cardinality"] = "one_to_one"
    result = run("edgeSvg", [edge, make_route()])
    assert isinstance(result, str)
    markers = re.findall(r'<path class="dmt-marker" d="([^"]*)"/>', result)
    assert len(markers) == 2
    assert markers[0] == "M 352 61 L 352 49"