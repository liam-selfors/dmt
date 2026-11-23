# hotdocs-criterion: sha256:53cb15fb22cdfd6995010ba4f1d258f7a5146201db5dede23441f41e1f6274c1
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(node_id, name):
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
        "columns": [
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "pk": True,
                "fk": False,
                "unique": False,
                "description": "",
                "classification": None,
            },
            {
                "name": "ref_id",
                "type": "bigint",
                "nullable": True,
                "pk": False,
                "fk": True,
                "unique": False,
                "description": "",
                "classification": None,
            },
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(source, target, name):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": ["ref_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": True,
        "mode": None,
        "change": None,
    }


def build_graph():
    # The single node has the smallest id, so ordering by node count
    # (not by id) must put the 3-node component first.
    single = "entity.shop.aaa"
    b = "entity.shop.bbb"
    c = "entity.shop.ccc"
    d = "entity.shop.ddd"
    nodes = [
        make_node(single, "aaa"),
        make_node(b, "bbb"),
        make_node(c, "ccc"),
        make_node(d, "ddd"),
    ]
    edges = [
        make_edge(b, c, "fk_bbb_ccc"),
        make_edge(c, d, "fk_ccc_ddd"),
    ]
    edges.sort(key=lambda e: e["id"])
    graph = {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }
    return graph, single, [b, c, d]


def rects_intersect(r1, r2):
    x1, y1, w1, h1 = r1
    x2, y2, w2, h2 = r2
    return x1 < x2 + w2 and x2 < x1 + w1 and y1 < y2 + h2 and y2 < y1 + h1


def test_ac_lay_004_components_stacked_lr_without_overlap():
    graph, single, big = build_graph()
    result = erd_layout.layout(graph, direction="LR")
    positions = field(result, "positions")

    rects = {}
    for node_id in [single] + big:
        pos = positions[node_id]
        rects[node_id] = (
            field(pos, "x"),
            field(pos, "y"),
            field(pos, "w"),
            field(pos, "h"),
        )

    # The 3-node component occupies y from 0.
    big_top = min(rects[n][1] for n in big)
    assert big_top == 0

    # The single node is below it by at least the component gap.
    big_bottom = max(rects[n][1] + rects[n][3] for n in big)
    single_y = rects[single][1]
    assert single_y >= big_bottom + 80

    # No two node rectangles intersect.
    ids = list(rects)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            assert not rects_intersect(rects[ids[i]], rects[ids[j]]), (
                ids[i],
                ids[j],
                rects[ids[i]],
                rects[ids[j]],
            )