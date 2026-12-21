# hotdocs-criterion: sha256:73c24b6067f17d31bb6c57eb672fe80aed7ebe144ef53e83df5d049feb9ac2b1
import xml.etree.ElementTree as ET

import erd_exporters

NS = "{http://www.w3.org/2000/svg}"

STYLE_LINE = (
    "<style>rect{fill:#fff;stroke:#333}text{font:12px sans-serif}"
    ".edge,.crowsfoot,.bar{fill:none;stroke:#555}</style>"
)


def _column(name, type_, *, nullable=True, pk=False, fk=False, unique=False):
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


def _node(name, columns):
    return {
        "id": "entity.shop." + name,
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
        "customer",
        [
            _column("id", "bigint", nullable=False, pk=True),
            _column("email", "string(320)", nullable=False, unique=True),
        ],
    )
    orders = _node(
        "orders",
        [
            _column("id", "bigint", nullable=False, pk=True),
            _column("customer_id", "bigint", nullable=False, fk=True),
            _column("amount", "decimal(10,2)"),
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


LAYOUT = {
    "positions": {
        "entity.shop.customer": {"x": 0, "y": 0, "w": 240, "h": 72},
        "entity.shop.orders": {"x": 360, "y": 10, "w": 240, "h": 90},
    },
    "routes": {
        "entity.shop.orders|fk_orders_customer": [[360, 55], [300, 55], [300, 36], [240, 36]],
    },
    "width": 600,
    "height": 100,
}


def _node_group(root, node_id):
    for g in root.iter(NS + "g"):
        if g.get("data-id") == node_id:
            return g
    raise AssertionError("no node group for " + node_id)


def _path_with_class(root, cls):
    found = [p for p in root.iter(NS + "path") if p.get("class") == cls]
    assert len(found) == 1, (cls, len(found))
    return found[0]


def test_svg_export_lays_out_nodes_and_edges_with_margin():
    out = erd_exporters.export(_graph(), "svg", layout=LAYOUT)

    assert isinstance(out, str)
    assert out.endswith("</svg>\n")
    root = ET.fromstring(out)
    assert out.split("\n")[1] == STYLE_LINE

    assert root.tag == NS + "svg"
    assert root.get("width") == "640"
    assert root.get("height") == "140"
    assert root.get("viewBox") == "0 0 640 140"

    customer = _node_group(root, "entity.shop.customer")
    rects = customer.findall(NS + "rect")
    assert len(rects) == 1
    rect = rects[0]
    assert rect.get("x") == "20"
    assert rect.get("y") == "20"
    assert rect.get("width") == "240"
    assert rect.get("height") == "72"
    texts = [(t.text, t.get("x"), t.get("y")) for t in customer.findall(NS + "text")]
    assert texts == [
        ("customer", "28", "40"),
        ("id bigint", "28", "62"),
        ("email string(320)", "28", "80"),
    ]

    orders = _node_group(root, "entity.shop.orders")
    rects = orders.findall(NS + "rect")
    assert len(rects) == 1
    rect = rects[0]
    assert rect.get("x") == "380"
    assert rect.get("y") == "30"
    assert rect.get("width") == "240"
    assert rect.get("height") == "90"
    otexts = orders.findall(NS + "text")
    assert otexts
    last = otexts[-1]
    assert last.text == "amount decimal(10,2)"
    assert last.get("x") == "388"
    assert last.get("y") == "108"

    edge = _path_with_class(root, "edge")
    assert edge.get("data-id") == "entity.shop.orders|fk_orders_customer"
    assert edge.get("d") == "M 380 75 L 320 75 L 320 56 L 260 56"

    crowsfoot = _path_with_class(root, "crowsfoot")
    assert crowsfoot.get("d") == "M 368 75 L 380 81 M 368 75 L 380 75 M 368 75 L 380 69"

    bar = _path_with_class(root, "bar")
    assert bar.get("d") == "M 268 50 L 268 62"