# hotdocs-criterion: sha256:8d849151b44954724d5072abeff1372ed551cf72ba131f853feca65032ab58c3
import xml.etree.ElementTree as ET

import pytest

import erd_exporters


DESCRIPTION = "x < y & \"z\" 'q'"


def make_graph():
    return {
        "nodes": [
            {
                "id": "entity.shop.a_b",
                "name": "a_b",
                "schema": "core",
                "database": None,
                "package": "shop",
                "resource_type": "entity",
                "relation_key": "core.a_b",
                "subject_area": None,
                "tags": [],
                "owner": None,
                "description": DESCRIPTION,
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
        ],
        "edges": [],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


LAYOUT = {
    "positions": {"entity.shop.a_b": {"x": 0, "y": 0, "w": 240, "h": 54}},
    "routes": {},
    "width": 240,
    "height": 54,
}


def test_ac_erdx_004_escaping_per_format():
    graph = make_graph()

    svg = erd_exporters.export(graph, "svg", layout=LAYOUT)
    dot = erd_exporters.export(graph, "dot")
    dbml = erd_exporters.export(graph, "dbml")

    assert isinstance(svg, str)
    assert isinstance(dot, str)
    assert isinstance(dbml, str)

    for name, out in (("svg", svg), ("dot", dot)):
        assert "&lt;" in out, name + " output lacks &lt;: " + out
        assert "&amp;" in out, name + " output lacks &amp;: " + out
        assert "&quot;" in out, name + " output lacks &quot;: " + out
        assert "<y" not in out, name + " output contains raw '<y': " + out
        assert "x < y" not in out, name + " output contains raw 'x < y': " + out

    # The SVG must be well-formed XML.
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")

    assert "\\'q\\'" in dbml, "dbml output lacks escaped quotes: " + dbml


def test_ac_erdx_004_unknown_format_raises():
    graph = make_graph()
    with pytest.raises(ValueError):
        erd_exporters.export(graph, "png")