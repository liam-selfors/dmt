# hotdocs-criterion: sha256:19294aa92db727e48f140c8e21f5d2227cbb423159907edd9920323809836934
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(node_id):
    name = node_id.split(".")[-1]
    return {
        "id": node_id,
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
        "columns": [],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(edge_id, source, target, name):
    return {
        "id": edge_id,
        "source": source,
        "target": target,
        "name": name,
        "columns": ["x_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def normalize_route(route):
    return [[int(p[0]), int(p[1])] for p in route]


def test_ac_lay_007_lr_two_parents_one_child_positions_bounds_and_routes():
    p1 = "entity.shop.p1"
    p2 = "entity.shop.p2"
    c1 = "entity.shop.c1"
    e1 = "entity.shop.c1|e1"
    e2 = "entity.shop.c1|e2"
    graph = {
        "nodes": [make_node(c1), make_node(p1), make_node(p2)],
        "edges": [
            make_edge(e1, c1, p1, "e1"),
            make_edge(e2, c1, p2, "e2"),
        ],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }

    result = erd_layout.layout(graph, direction="LR", column_mode="none")

    positions = field(result, "positions")
    expected_positions = {
        p1: (0, 0, 240, 36),
        p2: (0, 76, 240, 36),
        c1: (360, 38, 240, 36),
    }
    for node_id, (x, y, w, h) in expected_positions.items():
        pos = positions[node_id]
        got = (
            field(pos, "x"),
            field(pos, "y"),
            field(pos, "w"),
            field(pos, "h"),
        )
        assert got == (x, y, w, h), (node_id, got)

    assert field(result, "width") == 600
    assert field(result, "height") == 112

    routes = field(result, "routes")
    assert normalize_route(routes[e1]) == [[360, 56], [300, 56], [300, 18], [240, 18]]
    assert normalize_route(routes[e2]) == [[360, 56], [300, 56], [300, 94], [240, 94]]