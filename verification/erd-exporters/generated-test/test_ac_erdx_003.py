# hotdocs-criterion: sha256:c66ab5ac35a22d14b22b70a7b09276e383c09876edf7b55075f26a617e8c9d74
import xml.etree.ElementTree as ET

import erd_exporters


NS = "{http://www.w3.org/2000/svg}"


def _col(name, type_, nullable=True, pk=False, fk=False, unique=False):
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


def make_graph():
    customer = _node(
        "customer",
        [
            _col("id", "bigint", nullable=False, pk=True),
            _col("email", "string(320)", nullable=True),
        ],
    )
    orders = _node(
        "orders",
        [
            _col("id", "bigint", nullable=False, pk=True),
            _col("customer_id", "bigint", nullable=False, fk=True),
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

STYLE_LINE = (
    "<style>rect{fill:#fff;stroke:#333}text{font:12px sans-serif}"
    ".edge,.crowsfoot,.bar{fill:none;stroke:#555}</style>"
)


def _children(elem, tag):
    return [c for c in elem if c.tag in (NS + tag, tag)]


def _iter(elem, tag):
    return [e for e in elem.iter() if e.tag in (NS + tag, tag)]


def _node_group(root, node_id):
    groups = [g for g in _iter(root, "g") if g.get("data-id") == node_id]
    assert len(groups) == 1, node_id
    return groups[0]


def _texts(group):
    return [(t.text, t.get("x"), t.get("y")) for t in _children(group, "text")]


def _paths_by_class(root, cls):
    return [p for p in _iter(root, "path") if p.get("class") == cls]


def test_ac_erdx_003_svg_layout():
    out = erd_exporters.export(make_graph(), "svg", layout=LAYOUT)
    assert isinstance(out, str)
    assert out.endswith("</svg>\n")
    root = ET.fromstring(out)
    lines = out.split("\n")
    assert lines[1] == STYLE_LINE

    assert root.get("width") == "640"
    assert root.get("height") == "140"
    assert root.get("viewBox") == "0 0 640 140"

    cust = _node_group(root, "entity.shop.customer")
    rects = _children(cust, "rect")
    assert len(rects) == 1
    r = rects[0]
    assert (r.get("x"), r.get("y"), r.get("width"), r.get("height")) == ("20", "20", "240", "72")
    assert _texts(cust) == [
        ("customer", "28", "40"),
        ("id bigint", "28", "62"),
        ("email string(320)", "28", "80"),
    ]

    orders = _node_group(root, "entity.shop.orders")
    rects = _children(orders, "rect")
    assert len(rects) == 1
    r = rects[0]
    assert (r.get("x"), r.get("y"), r.get("width"), r.get("height")) == ("380", "30", "240", "90")
    otexts = _texts(orders)
    assert otexts, "orders node has no text"
    assert otexts[-1] == ("amount decimal(10,2)", "388", "108")

    edges = _paths_by_class(root, "edge")
    assert len(edges) == 1
    assert edges[0].get("data-id") == "entity.shop.orders|fk_orders_customer"
    assert edges[0].get("d") == "M 380 75 L 320 75 L 320 56 L 260 56"

    crows = _paths_by_class(root, "crowsfoot")
    assert len(crows) == 1
    assert crows[0].get("d") == "M 368 75 L 380 81 M 368 75 L 380 75 M 368 75 L 380 69"

    bars = _paths_by_class(root, "bar")
    assert len(bars) == 1
    assert bars[0].get("d") == "M 268 50 L 268 62"