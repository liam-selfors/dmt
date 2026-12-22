# hotdocs-criterion: sha256:a0f881f0a6b9ba386a9557b5fc7889eb206cfe78b68bbfee65fbb79eb1af9794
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
        "subject_area": None,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(source, target, name, columns, referenced):
    return {
        "id": "entity.shop." + source + "|" + name,
        "source": "entity.shop." + source,
        "target": "entity.shop." + target,
        "name": name,
        "columns": columns,
        "referenced_columns": referenced,
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def build_graph():
    # Single-node component gets the smallest id ("a") so ordering by node
    # count must place the 3-node component first.
    nodes = [
        make_node("a", [make_column("id", pk=True)]),
        make_node("customer", [make_column("id", pk=True)]),
        make_node(
            "orders",
            [make_column("id", pk=True), make_column("customer_id", fk=True)],
        ),
        make_node(
            "payments",
            [make_column("id", pk=True), make_column("order_id", fk=True)],
        ),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges = [
        make_edge("orders", "customer", "fk_orders_customer", ["customer_id"], ["id"]),
        make_edge("payments", "orders", "fk_payments_order", ["order_id"], ["id"]),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def rects_intersect(r1, r2):
    return (
        r1[0] < r2[0] + r2[2]
        and r2[0] < r1[0] + r1[2]
        and r1[1] < r2[1] + r2[3]
        and r2[1] < r1[1] + r1[3]
    )


def test_ac_lay_004_components_stacked_lr_without_overlap():
    graph = build_graph()
    result = erd_layout.layout(graph, direction="LR")
    positions = field(result, "positions")

    def rect(node_id):
        p = positions[node_id]
        return (field(p, "x"), field(p, "y"), field(p, "w"), field(p, "h"))

    big = ["entity.shop.customer", "entity.shop.orders", "entity.shop.payments"]
    single = "entity.shop.a"
    for nid in big + [single]:
        assert nid in positions

    big_rects = [rect(n) for n in big]
    single_rect = rect(single)

    # The 3-node component occupies y from 0.
    assert min(r[1] for r in big_rects) == 0

    # The single node is below it by at least 80.
    big_bottom = max(r[1] + r[3] for r in big_rects)
    assert single_rect[1] >= big_bottom + 80

    # No two node rectangles intersect.
    all_rects = big_rects + [single_rect]
    for i in range(len(all_rects)):
        for j in range(i + 1, len(all_rects)):
            assert not rects_intersect(all_rects[i], all_rects[j]), (
                all_rects[i],
                all_rects[j],
            )