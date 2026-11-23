# hotdocs-criterion: sha256:1c667dd63c0f1cb411610ac80491f5c358b24ee7248df0dd2502765d86f86eef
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
            {"name": "id", "type": "bigint", "nullable": False,
             "pk": True, "fk": False, "unique": False,
             "description": "", "classification": None},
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
        "edges": sorted((make_edge(*e) for e in edges), key=lambda e: e["id"]),
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def norm_route(route):
    return [[int(p[0]), int(p[1])] for p in route]


def xy_of(layout, node_id):
    pos = field(layout, "positions")[node_id]
    return (field(pos, "x"), field(pos, "y"))


def test_ac_lay_009_route_points():
    graph1 = make_graph(
        ["c", "x", "y"],
        [("ex", "x", "c"), ("xy", "x", "y"), ("yx", "y", "x")],
    )
    graph2 = make_graph(["s"], [("ss", "s", "s")])

    lay1 = erd_layout.layout(graph1, direction="LR", column_mode="none")
    lay2_lr = erd_layout.layout(graph2, direction="LR", column_mode="none")
    lay2_tb = erd_layout.layout(graph2, direction="TB", column_mode="none")

    assert xy_of(lay1, "x") == (360, 0)
    assert xy_of(lay1, "y") == (360, 76)
    assert xy_of(lay1, "c") == (0, 38)

    routes1 = field(lay1, "routes")
    assert norm_route(routes1["xy"]) == [[600, 18], [620, 18], [620, 94], [600, 94]]
    assert norm_route(routes1["yx"]) == [[600, 94], [620, 94], [620, 18], [600, 18]]
    assert norm_route(routes1["ex"]) == [[360, 18], [300, 18], [300, 56], [240, 56]]

    assert norm_route(field(lay2_lr, "routes")["ss"]) == [[240, 9], [280, 9], [280, 27], [240, 27]]
    assert norm_route(field(lay2_tb, "routes")["ss"]) == [[60, 36], [60, 76], [180, 76], [180, 36]]