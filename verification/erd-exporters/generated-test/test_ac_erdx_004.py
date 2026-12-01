# hotdocs-criterion: sha256:9161500838d42c209079b790ddddddc0257f8343aa92c122c368376552214b56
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


def make_layout():
    return {
        "positions": {"entity.shop.a_b": {"x": 0, "y": 0, "w": 240, "h": 54}},
        "routes": {},
        "width": 240,
        "height": 54,
    }


def test_ac_erdx_004_escaping_and_unknown_format():
    graph = make_graph()
    layout = make_layout()

    svg = erd_exporters.export(graph, "svg", layout=layout)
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

    # The SVG must be well-formed XML.
    ET.fromstring(svg)

    assert "\\'q\\'" in dbml, dbml

    with pytest.raises(ValueError):
        erd_exporters.export(graph, "png")