# hotdocs-criterion: sha256:50a868e53d3b00645b08e788e0363581b72535b0a0220a439b6f7c76431e4872
"""AC-ERDX-006: a vertical route exercises the crow's foot and bar direction terms."""

import xml.etree.ElementTree as ET

import erd_exporters


SVG_NS = "{http://www.w3.org/2000/svg}"


def _column(name, type_, *, nullable=False, pk=False, fk=False, unique=False):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": None,
    }


def _node(node_id, name, columns):
    return {
        "id": node_id,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _graph():
    customer = _node(
        "entity.shop.customer",
        "customer",
        [
            _column("id", "bigint", pk=True),
            _column("name", "varchar"),
        ],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        [
            _column("id", "bigint", pk=True),
            _column("customer_id", "bigint", fk=True),
            _column("amount", "decimal(10,2)", nullable=True),
        ],
    )
    edge = {
        "id": "entity.shop.orders|fk_orders_customer",
        "source": "entity.shop.orders",
        "target": "entity.shop.customer",
        "name": "fk_orders_customer",
        "columns": ["customer_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }
    return {
        "nodes": [customer, orders],
        "edges": [edge],
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def _layout():
    return {
        "positions": {
            "entity.shop.customer": {"x": 0, "y": 0, "w": 240, "h": 72},
            "entity.shop.orders": {"x": 0, "y": 192, "w": 240, "h": 90},
        },
        "routes": {
            "entity.shop.orders|fk_orders_customer": [[120, 200], [120, 160], [120, 90]],
        },
        "width": 240,
        "height": 282,
    }


def _paths_by_class(svg_text):
    root = ET.fromstring(svg_text)
    found = {}
    for el in root.iter():
        tag = el.tag
        if tag == SVG_NS + "path" or tag == "path":
            cls = el.get("class")
            found.setdefault(cls, []).append(el)
    return found


def test_vertical_route_edge_crowsfoot_and_bar():
    svg = erd_exporters.export(_graph(), "svg", layout=_layout())
    assert isinstance(svg, str)

    paths = _paths_by_class(svg)

    edges = paths.get("edge", [])
    assert len(edges) == 1
    assert edges[0].get("data-id") == "entity.shop.orders|fk_orders_customer"
    assert edges[0].get("d") == "M 140 220 L 140 180 L 140 110"

    crowsfeet = paths.get("crowsfoot", [])
    assert len(crowsfeet) == 1
    assert crowsfeet[0].get("d") == (
        "M 140 208 L 146 220 M 140 208 L 140 220 M 140 208 L 134 220"
    )

    bars = paths.get("bar", [])
    assert len(bars) == 1
    assert bars[0].get("d") == "M 134 118 L 146 118"


def test_vertical_route_path_lines_verbatim():
    svg = erd_exporters.export(_graph(), "svg", layout=_layout())
    lines = svg.split("\n")
    assert (
        '<path class="edge" data-id="entity.shop.orders|fk_orders_customer" '
        'd="M 140 220 L 140 180 L 140 110"/>'
    ) in lines
    assert (
        '<path class="crowsfoot" '
        'd="M 140 208 L 146 220 M 140 208 L 140 220 M 140 208 L 134 220"/>'
    ) in lines
    assert '<path class="bar" d="M 134 118 L 146 118"/>' in lines