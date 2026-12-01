# hotdocs-criterion: sha256:5d44c405add32ea1f840f6e7ce0d46bf764ce4538c8adbb4f8f850ec457ab39a
import xml.etree.ElementTree as ET

import erd_exporters


SVG_NS = "{http://www.w3.org/2000/svg}"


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


def _col(name, type_, nullable=False, pk=False, fk=False, unique=False):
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


def _graph():
    customer = _node(
        "entity.shop.customer",
        "customer",
        [
            _col("id", "bigint", pk=True),
            _col("name", "varchar", nullable=True),
        ],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        [
            _col("id", "bigint", pk=True),
            _col("customer_id", "bigint", fk=True),
            _col("amount", "decimal(10,2)", nullable=True),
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


def _paths_by_class(svg_text, cls):
    root = ET.fromstring(svg_text)
    found = []
    for el in root.iter():
        tag = el.tag
        if tag == SVG_NS + "path" or tag == "path":
            if el.get("class") == cls:
                found.append(el)
    return found


def test_ac_erdx_006_vertical_route_markers():
    out = erd_exporters.export(_graph(), "svg", layout=_layout())
    assert isinstance(out, str)

    edges = _paths_by_class(out, "edge")
    assert len(edges) == 1
    assert edges[0].get("data-id") == "entity.shop.orders|fk_orders_customer"
    assert edges[0].get("d") == "M 140 220 L 140 180 L 140 110"

    feet = _paths_by_class(out, "crowsfoot")
    assert len(feet) == 1
    assert feet[0].get("d") == (
        "M 140 208 L 146 220 M 140 208 L 140 220 M 140 208 L 134 220"
    )

    bars = _paths_by_class(out, "bar")
    assert len(bars) == 1
    assert bars[0].get("d") == "M 134 118 L 146 118"