# hotdocs-criterion: sha256:1c5ae0af5b1ee7d84138990332e73c17705768c4353aeded7944381f3cbf6d4b
import xml.etree.ElementTree as ET

import erd_exporters


SVG_NS = "{http://www.w3.org/2000/svg}"


def make_graph():
    customer = {
        "id": "entity.shop.customer",
        "name": "customer",
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core.customer",
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": "",
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False,
             "pk": True, "fk": False, "unique": False,
             "description": "", "classification": None},
            {"name": "email", "type": "varchar", "nullable": False,
             "pk": False, "fk": False, "unique": True,
             "description": "", "classification": None},
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }
    orders = {
        "id": "entity.shop.orders",
        "name": "orders",
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core.orders",
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": "",
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False,
             "pk": True, "fk": False, "unique": False,
             "description": "", "classification": None},
            {"name": "customer_id", "type": "bigint", "nullable": False,
             "pk": False, "fk": True, "unique": False,
             "description": "", "classification": None},
            {"name": "amount", "type": "decimal(10,2)", "nullable": True,
             "pk": False, "fk": False, "unique": False,
             "description": "", "classification": None},
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }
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


LAYOUT = {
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


def _paths_by_class(svg_text, cls):
    root = ET.fromstring(svg_text)
    found = []
    for el in root.iter():
        tag = el.tag
        if tag.startswith(SVG_NS):
            tag = tag[len(SVG_NS):]
        if tag == "path" and el.get("class") == cls:
            found.append(el)
    return found


def test_ac_erdx_006_vertical_route_markers():
    out = erd_exporters.export(make_graph(), "svg", layout=LAYOUT)
    assert isinstance(out, str)

    edges = _paths_by_class(out, "edge")
    assert len(edges) == 1
    assert edges[0].get("data-id") == "entity.shop.orders|fk_orders_customer"
    assert edges[0].get("d") == "M 140 220 L 140 180 L 140 110"

    feet = _paths_by_class(out, "crowsfoot")
    assert len(feet) == 1
    assert feet[0].get("d") == "M 140 208 L 146 220 M 140 208 L 140 220 M 140 208 L 134 220"

    bars = _paths_by_class(out, "bar")
    assert len(bars) == 1
    assert bars[0].get("d") == "M 134 118 L 146 118"