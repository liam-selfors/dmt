# hotdocs-criterion: sha256:cf6c24928e897713aaeb3b3140d616c59b4fce9aa02e81500ab50aeb45303068
"""AC-ERDX-004: every format escapes names and descriptions (R-ERDX-003)."""

import xml.etree.ElementTree as ET

import pytest

import erd_exporters


DESCRIPTION = "x < y & \"z\" 'q'"


def _graph():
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


def _layout():
    return {
        "positions": {"entity.shop.a_b": {"x": 0, "y": 0, "w": 240, "h": 54}},
        "routes": {},
        "width": 240,
        "height": 54,
    }


def test_ac_erdx_004_escaping_across_formats():
    graph = _graph()

    svg = erd_exporters.export(graph, "svg", layout=_layout())
    dot = erd_exporters.export(graph, "dot")
    dbml = erd_exporters.export(graph, "dbml")

    assert isinstance(svg, str)
    assert isinstance(dot, str)
    assert isinstance(dbml, str)

    for name, out in (("svg", svg), ("dot", dot)):
        assert "&lt;" in out, name + " output lacks &lt;"
        assert "&amp;" in out, name + " output lacks &amp;"
        assert "&quot;" in out, name + " output lacks &quot;"
        assert "<y" not in out, name + " output contains raw <y"

    # The SVG must be well-formed XML.
    ET.fromstring(svg)

    # DBML notes escape single quotes as \'
    assert "\\'q\\'" in dbml

    with pytest.raises(ValueError):
        erd_exporters.export(graph, "png")