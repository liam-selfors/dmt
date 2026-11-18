# hotdocs-criterion: sha256:e38c79fdedd43cc99f8543680f54a50017a00ab166343198f67c3a5665732258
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
            }
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(edge_id, source, target):
    return {
        "id": edge_id,
        "source": source,
        "target": target,
        "name": edge_id,
        "columns": ["id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def make_graph(node_ids, edges):
    return {
        "nodes": [make_node(n) for n in sorted(node_ids)],
        "edges": [make_edge(*e) for e in sorted(edges)],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def norm_route(route):
    return [[int(p[0]), int(p[1])] for p in route]


def xy_of(positions, node_id):
    pos = positions[node_id]
    return (field(pos, "x"), field(pos, "y"))


def test_ac_lay_009_cycle_and_self_edge_routes():
    graph1 = make_graph(
        ["c", "x", "y"],
        [("ex", "x", "c"), ("xy", "x", "y"), ("yx", "y", "x")],
    )
    result1 = erd_layout.layout(graph1, direction="LR", column_mode="none")
    positions1 = field(result1, "positions")
    routes1 = field(result1, "routes")

    assert xy_of(positions1, "x") == (360, 0)
    assert xy_of(positions1, "y") == (360, 76)
    assert xy_of(positions1, "c") == (0, 38)

    assert norm_route(routes1["xy"]) == [[600, 18], [620, 18], [620, 94], [600, 94]]
    assert norm_route(routes1["yx"]) == [[600, 94], [620, 94], [620, 18], [600, 18]]
    assert norm_route(routes1["ex"]) == [[360, 18], [300, 18], [300, 56], [240, 56]]

    graph2 = make_graph(["s"], [("ss", "s", "s")])

    result_lr = erd_layout.layout(graph2, direction="LR", column_mode="none")
    routes_lr = field(result_lr, "routes")
    assert norm_route(routes_lr["ss"]) == [[240, 9], [280, 9], [280, 27], [240, 27]]

    result_tb = erd_layout.layout(graph2, direction="TB", column_mode="none")
    routes_tb = field(result_tb, "routes")
    assert norm_route(routes_tb["ss"]) == [[60, 36], [60, 76], [180, 76], [180, 36]]