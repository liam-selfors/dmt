# hotdocs-criterion: sha256:7588f604c20c19371d9a6f50737151c7dca53610bd5a27d24fbad742c15b1e1f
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
        "edges": sorted(
            [make_edge(e, s, t) for (e, s, t) in edges], key=lambda d: d["id"]
        ),
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def as_points(route):
    return [[int(p[0]), int(p[1])] for p in route]


def pos(layout, node_id):
    p = field(layout, "positions")[node_id]
    return (field(p, "x"), field(p, "y"))


def route(layout, edge_id):
    return as_points(field(layout, "routes")[edge_id])


def test_ac_lay_009_routes_cycle_and_self_edges():
    graph1 = make_graph(
        ["c", "x", "y"],
        [("ex", "x", "c"), ("xy", "x", "y"), ("yx", "y", "x")],
    )
    lay1 = erd_layout.layout(graph1, direction="LR", column_mode="none")

    assert pos(lay1, "x") == (360, 0)
    assert pos(lay1, "y") == (360, 76)
    assert pos(lay1, "c") == (0, 38)
    assert route(lay1, "xy") == [[600, 18], [620, 18], [620, 94], [600, 94]]
    assert route(lay1, "yx") == [[600, 94], [620, 94], [620, 18], [600, 18]]
    assert route(lay1, "ex") == [[360, 18], [300, 18], [300, 56], [240, 56]]

    graph2 = make_graph(["s"], [("ss", "s", "s")])
    lay_lr = erd_layout.layout(graph2, direction="LR", column_mode="none")
    assert route(lay_lr, "ss") == [[240, 9], [280, 9], [280, 27], [240, 27]]

    lay_tb = erd_layout.layout(graph2, direction="TB", column_mode="none")
    assert route(lay_tb, "ss") == [[60, 36], [60, 76], [180, 76], [180, 36]]