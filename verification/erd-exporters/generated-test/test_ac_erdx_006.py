# hotdocs-criterion: sha256:798559294e53bc79d85d4b8d8a1d62b0916e99694bad68a84e5af4dee6ac58d1
import xml.etree.ElementTree as ET

import erd_exporters


SVG_NS = "{http://www.w3.org/2000/svg}"


def col(name, type_, *, nullable=True, pk=False, fk=False, unique=False):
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


def node(id_, name, columns):
    return {
        "id": id_,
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


def make_graph():
    customer = node(
        "entity.shop.customer",
        "customer",
        [
            col("id", "bigint", nullable=False, pk=True),
            col("name", "varchar"),
        ],
    )
    orders = node(
        "entity.shop.orders",
        "orders",
        [
            col("id", "bigint", nullable=False, pk=True),
            col("customer_id", "bigint", nullable=False, fk=True),
            col("amount", "decimal(10,2)"),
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


def make_layout():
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


def paths_by_class(svg_text):
    root = ET.fromstring(svg_text)
    found = {}
    for el in root.iter():
        tag = el.tag
        if tag.startswith(SVG_NS):
            tag = tag[len(SVG_NS):]
        if tag != "path":
            continue
        cls = el.get("class")
        found.setdefault(cls, []).append(el)
    return found


def test_ac_erdx_006_vertical_route_markers(tmp_path):
    graph = make_graph()
    layout = make_layout()

    out = erd_exporters.export(graph, "svg", layout=layout, repo_root=str(tmp_path))

    assert isinstance(out, str)
    found = paths_by_class(out)

    edges = found.get("edge", [])
    assert len(edges) == 1
    assert edges[0].get("data-id") == "entity.shop.orders|fk_orders_customer"
    assert edges[0].get("d") == "M 140 220 L 140 180 L 140 110"

    feet = found.get("crowsfoot", [])
    assert len(feet) == 1
    assert feet[0].get("d") == "M 140 208 L 146 220 M 140 208 L 140 220 M 140 208 L 134 220"

    bars = found.get("bar", [])
    assert len(bars) == 1
    assert bars[0].get("d") == "M 134 118 L 146 118"