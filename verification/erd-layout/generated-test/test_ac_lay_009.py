# hotdocs-criterion: sha256:497f884d35b7cd5baab0afafd315aa1e2e421c3b9a3d0d35e1e4859240980c02
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def get_key(mapping, key):
    if isinstance(mapping, dict):
        return mapping[key]
    return getattr(mapping, key)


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
        "columns": ["ref_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def make_graph(node_ids, edges):
    return {
        "nodes": [make_node(n) for n in sorted(node_ids)],
        "edges": sorted([make_edge(*e) for e in edges], key=lambda e: e["id"]),
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def norm_route(route):
    return [[int(p[0]), int(p[1])] for p in route]


def pos_xy(layout, node_id):
    pos = get_key(field(layout, "positions"), node_id)
    return (field(pos, "x"), field(pos, "y"))


def route_of(layout, edge_id):
    return norm_route(get_key(field(layout, "routes"), edge_id))


def test_ac_lay_009_routes_for_cycles_and_self_edges():
    graph1 = make_graph(
        ["c", "x", "y"],
        [("ex", "x", "c"), ("xy", "x", "y"), ("yx", "y", "x")],
    )
    graph2 = make_graph(["s"], [("ss", "s", "s")])

    lay1 = erd_layout.layout(graph1, direction="LR", column_mode="none")
    lay2_lr = erd_layout.layout(graph2, direction="LR", column_mode="none")
    lay2_tb = erd_layout.layout(graph2, direction="TB", column_mode="none")

    assert pos_xy(lay1, "x") == (360, 0)
    assert pos_xy(lay1, "y") == (360, 76)
    assert pos_xy(lay1, "c") == (0, 38)

    assert route_of(lay1, "xy") == [[600, 18], [620, 18], [620, 94], [600, 94]]
    assert route_of(lay1, "yx") == [[600, 94], [620, 94], [620, 18], [600, 18]]
    assert route_of(lay1, "ex") == [[360, 18], [300, 18], [300, 56], [240, 56]]

    assert route_of(lay2_lr, "ss") == [[240, 9], [280, 9], [280, 27], [240, 27]]
    assert route_of(lay2_tb, "ss") == [[60, 36], [60, 76], [180, 76], [180, 36]]