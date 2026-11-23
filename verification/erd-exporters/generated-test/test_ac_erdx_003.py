# hotdocs-criterion: sha256:d4349630cc8ed250a5ef95002b7f25497acf3c54ca18fcc0e04d510b5d09d24d
import xml.etree.ElementTree as ET

import erd_exporters


SVG_NS = "{http://www.w3.org/2000/svg}"

STYLE_LINE = (
    "<style>rect{fill:#fff;stroke:#333}text{font:12px sans-serif}"
    ".edge,.crowsfoot,.bar{fill:none;stroke:#555}</style>"
)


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
            _column("id", "bigint", False, True, False, False),
            _column("email", "string(320)", True, False, False, False),
        ],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        [
            _column("id", "bigint", False, True, False, False),
            _column("customer_id", "bigint", False, False, True, False),
            _column("amount", "decimal(10,2)", True, False, False, False),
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


def _tag(el):
    tag = el.tag
    if tag.startswith("{"):
        tag = tag.split("}", 1)[1]
    return tag


def _node_group(root, node_id):
    for el in root.iter():
        if _tag(el) == "g" and el.get("class") == "node" and el.get("data-id") == node_id:
            return el
    raise AssertionError("no node group for " + node_id)


def _children(group, name):
    return [c for c in group if _tag(c) == name]


def _path(root, cls):
    found = [el for el in root.iter() if _tag(el) == "path" and el.get("class") == cls]
    assert len(found) == 1, (cls, len(found))
    return found[0]


def test_ac_erdx_003_svg_layout():
    out = erd_exporters.export(_graph(), "svg", layout=LAYOUT)

    assert isinstance(out, str)
    assert out.endswith("</svg>\n")
    root = ET.fromstring(out)
    lines = out.split("\n")
    assert lines[1] == STYLE_LINE

    assert root.get("width") == "640"
    assert root.get("height") == "140"
    assert root.get("viewBox") == "0 0 640 140"

    customer = _node_group(root, "entity.shop.customer")
    rects = _children(customer, "rect")
    assert len(rects) == 1
    rect = rects[0]
    assert rect.get("x") == "20"
    assert rect.get("y") == "20"
    assert rect.get("width") == "240"
    assert rect.get("height") == "72"
    texts = [(t.text, t.get("x"), t.get("y")) for t in _children(customer, "text")]
    assert texts == [
        ("customer", "28", "40"),
        ("id bigint", "28", "62"),
        ("email string(320)", "28", "80"),
    ]

    orders = _node_group(root, "entity.shop.orders")
    rects = _children(orders, "rect")
    assert len(rects) == 1
    rect = rects[0]
    assert rect.get("x") == "380"
    assert rect.get("y") == "30"
    assert rect.get("width") == "240"
    assert rect.get("height") == "90"
    otexts = _children(orders, "text")
    assert otexts
    last = otexts[-1]
    assert last.text == "amount decimal(10,2)"
    assert last.get("x") == "388"
    assert last.get("y") == "108"

    assert _path(root, "edge").get("d") == "M 380 75 L 320 75 L 320 56 L 260 56"
    assert _path(root, "crowsfoot").get("d") == (
        "M 368 75 L 380 81 M 368 75 L 380 75 M 368 75 L 380 69"
    )
    assert _path(root, "bar").get("d") == "M 268 50 L 268 62"