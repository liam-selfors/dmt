# hotdocs-criterion: sha256:89f08ad6847de39058842f19883f166173f9623658379bf038333e58d4b86f24
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(name):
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
                "name": "parent_id",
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
        "id": "entity.shop." + source + "|" + name,
        "source": "entity.shop." + source,
        "target": "entity.shop." + target,
        "name": name,
        "columns": ["parent_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": True,
        "mode": None,
        "change": None,
    }


def build_graph():
    # The single node has the smallest id so ordering must be by node count first.
    nodes = [make_node("aaa_single"), make_node("b1"), make_node("b2"), make_node("b3")]
    edges = [
        make_edge("b1", "b2", "fk_b1_b2"),
        make_edge("b2", "b3", "fk_b2_b3"),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def rect(pos):
    return (
        int(field(pos, "x")),
        int(field(pos, "y")),
        int(field(pos, "w")),
        int(field(pos, "h")),
    )


def intersects(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def test_ac_lay_004_components_stacked_lr_without_overlap():
    graph = build_graph()
    result = erd_layout.layout(graph, direction="LR")
    positions = field(result, "positions")

    big_ids = ["entity.shop.b1", "entity.shop.b2", "entity.shop.b3"]
    single_id = "entity.shop.aaa_single"
    for node_id in big_ids + [single_id]:
        assert node_id in positions

    big_rects = [rect(positions[i]) for i in big_ids]
    single_rect = rect(positions[single_id])

    # The 3-node component occupies y from 0.
    assert min(r[1] for r in big_rects) == 0

    # The single node is below it by at least 80.
    big_bottom = max(r[1] + r[3] for r in big_rects)
    assert single_rect[1] - big_bottom >= 80

    # No two node rectangles intersect.
    all_rects = big_rects + [single_rect]
    for i in range(len(all_rects)):
        for j in range(i + 1, len(all_rects)):
            assert not intersects(all_rects[i], all_rects[j]), (all_rects[i], all_rects[j])