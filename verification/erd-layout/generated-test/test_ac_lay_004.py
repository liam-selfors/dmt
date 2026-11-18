# hotdocs-criterion: sha256:3c4ce97f280636b2654acd4b3ba8bb6220adce864075bda21047ed8b2e3cff84
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_column(name, pk=False, fk=False, unique=False, nullable=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": nullable,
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


def make_edge(source_name, target_name, fk_name, column):
    source = "entity.shop." + source_name
    return {
        "id": source + "|" + fk_name,
        "source": source,
        "target": "entity.shop." + target_name,
        "name": fk_name,
        "columns": [column],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def make_graph():
    nodes = [
        # Single-node component; its id sorts first, so ordering must be by node count.
        make_node("audit", [make_column("id", pk=True), make_column("note")]),
        make_node("customer", [make_column("id", pk=True), make_column("name")]),
        make_node(
            "order_items",
            [make_column("id", pk=True), make_column("order_id", fk=True)],
        ),
        make_node(
            "orders",
            [make_column("id", pk=True), make_column("customer_id", fk=True)],
        ),
    ]
    edges = [
        make_edge("order_items", "orders", "fk_order_items_order", "order_id"),
        make_edge("orders", "customer", "fk_orders_customer", "customer_id"),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def rect(position):
    return (
        int(field(position, "x")),
        int(field(position, "y")),
        int(field(position, "w")),
        int(field(position, "h")),
    )


def intersects(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def test_ac_lay_004_components_stacked_lr_without_overlap():
    graph = make_graph()
    result = erd_layout.layout(graph, direction="LR")
    positions = field(result, "positions")

    big_ids = ["entity.shop.customer", "entity.shop.order_items", "entity.shop.orders"]
    single_id = "entity.shop.audit"

    for node_id in big_ids + [single_id]:
        assert node_id in positions, node_id

    big_rects = [rect(positions[node_id]) for node_id in big_ids]
    single_rect = rect(positions[single_id])

    # The 3-node component occupies y from 0.
    assert min(r[1] for r in big_rects) == 0

    # The single node is below it by at least the component gap of 80.
    big_bottom = max(r[1] + r[3] for r in big_rects)
    assert single_rect[1] >= big_bottom + 80

    # No two node rectangles intersect.
    all_rects = big_rects + [single_rect]
    for i in range(len(all_rects)):
        for j in range(i + 1, len(all_rects)):
            assert not intersects(all_rects[i], all_rects[j]), (all_rects[i], all_rects[j])