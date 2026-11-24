# hotdocs-criterion: sha256:11204f9bb63af3608f9664fd3d9a45eeb1f1dbd3deab0230654e2ecb58e1d6c9
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_column(name, pk=False, fk=False, unique=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": not pk,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": None,
    }


def make_node(name, columns):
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


def make_edge(source, target, name, columns):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": columns,
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def build_graph():
    # Single isolated node has the smallest id, so ordering must be by node
    # count first for the 3-node component to come first.
    lone = make_node("aaa_lone", [make_column("id", pk=True)])
    customer = make_node("customer", [make_column("id", pk=True)])
    orders = make_node(
        "orders",
        [make_column("id", pk=True), make_column("customer_id", fk=True)],
    )
    items = make_node(
        "order_items",
        [
            make_column("id", pk=True),
            make_column("order_id", fk=True),
            make_column("note"),
        ],
    )
    nodes = sorted([lone, customer, orders, items], key=lambda n: n["id"])
    edges = [
        make_edge("entity.shop.orders", "entity.shop.customer",
                  "fk_orders_customer", ["customer_id"]),
        make_edge("entity.shop.order_items", "entity.shop.orders",
                  "fk_items_order", ["order_id"]),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def rect(pos):
    return (
        field(pos, "x"),
        field(pos, "y"),
        field(pos, "w"),
        field(pos, "h"),
    )


def intersects(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def test_ac_lay_004_components_stacked_lr_without_overlap():
    graph = build_graph()
    result = erd_layout.layout(graph, direction="LR")
    positions = field(result, "positions")

    big_ids = [
        "entity.shop.customer",
        "entity.shop.orders",
        "entity.shop.order_items",
    ]
    lone_id = "entity.shop.aaa_lone"

    rects = {}
    for node_id in big_ids + [lone_id]:
        rects[node_id] = rect(positions[node_id])

    big_top = min(rects[i][1] for i in big_ids)
    big_bottom = max(rects[i][1] + rects[i][3] for i in big_ids)
    assert big_top == 0

    lone_y = rects[lone_id][1]
    assert lone_y >= big_bottom + 80

    ids = list(rects)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            assert not intersects(rects[ids[i]], rects[ids[j]]), (
                ids[i], ids[j], rects[ids[i]], rects[ids[j]]
            )