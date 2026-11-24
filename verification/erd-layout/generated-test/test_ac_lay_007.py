# hotdocs-criterion: sha256:b9d3c5b8554601099443a38125e05d4ed13c9ca0f430c5a0882767aded30d017
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(node_id):
    return {
        "id": node_id,
        "name": node_id,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + node_id,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": [],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(edge_id, source, target):
    return {
        "id": edge_id,
        "source": source,
        "target": target,
        "name": edge_id,
        "columns": ["x"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def make_graph():
    return {
        "nodes": [make_node("c1"), make_node("p1"), make_node("p2")],
        "edges": [make_edge("e1", "c1", "p1"), make_edge("e2", "c1", "p2")],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def box(pos):
    return (
        int(field(pos, "x")),
        int(field(pos, "y")),
        int(field(pos, "w")),
        int(field(pos, "h")),
    )


def norm_route(route):
    return [[int(p[0]), int(p[1])] for p in route]


def test_ac_lay_007_two_parents_one_child_lr_none():
    result = erd_layout.layout(make_graph(), direction="LR", column_mode="none")

    positions = field(result, "positions")
    assert box(positions["p1"]) == (0, 0, 240, 36)
    assert box(positions["p2"]) == (0, 76, 240, 36)
    assert box(positions["c1"]) == (360, 38, 240, 36)

    assert field(result, "width") == 600
    assert field(result, "height") == 112

    routes = field(result, "routes")
    assert norm_route(routes["e1"]) == [[360, 56], [300, 56], [300, 18], [240, 18]]
    assert norm_route(routes["e2"]) == [[360, 56], [300, 56], [300, 94], [240, 94]]