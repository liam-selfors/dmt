# hotdocs-criterion: sha256:22c83c5b97b4ed09c752b38a8ea3cc87e8794fc814d7a117e69dbe18e4a4d81e
import xml.etree.ElementTree as ET

import erd_exporters


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_, nullable, pk, fk, unique):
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
            _column("id", "bigint", False, True, False, False),
            _column("email", "varchar(255)", True, False, False, False),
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
            _column("id", "bigint", False, True, False, False),
            _column("customer_id", "bigint", False, False, True, False),
            _column("amount", "decimal(10,2)", True, False, False, False),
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
    result = {}
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else el.tag
        if tag != "path":
            continue
        cls = el.get("class")
        result.setdefault(cls, []).append(el)
    return result


def test_ac_erdx_006_vertical_route_markers():
    out = erd_exporters.export(_graph(), "svg", layout=_layout())
    assert isinstance(out, str)

    paths = _paths_by_class(out)

    edges = paths.get("edge", [])
    assert len(edges) == 1
    assert edges[0].get("data-id") == "entity.shop.orders|fk_orders_customer"
    assert edges[0].get("d") == "M 140 220 L 140 180 L 140 110"

    crowsfeet = paths.get("crowsfoot", [])
    assert len(crowsfeet) == 1
    assert crowsfeet[0].get("d") == "M 140 208 L 146 220 M 140 208 L 140 220 M 140 208 L 134 220"

    bars = paths.get("bar", [])
    assert len(bars) == 1
    assert bars[0].get("d") == "M 134 118 L 146 118"