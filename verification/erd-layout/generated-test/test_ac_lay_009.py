# hotdocs-criterion: sha256:e72b10bfc67e8827ad3e36ba982fa429abe4c0324f334e50433d56255323b507
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(node_id, name):
    return {
        "id": node_id,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "p",
        "resource_type": "entity",
        "relation_key": "core." + name,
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


def make_edge(edge_id, source, target, name):
    return {
        "id": edge_id,
        "source": source,
        "target": target,
        "name": name,
        "columns": ["ref_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def make_graph(nodes, edges):
    nodes = sorted(nodes, key=lambda n: n["id"])
    edges = sorted(edges, key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["p"],
    }


def norm_route(route):
    return [[int(pt[0]), int(pt[1])] for pt in route]


def xy(layout, node_id):
    pos = field(layout, "positions")[node_id]
    return (field(pos, "x"), field(pos, "y"))


C = "entity.p.c"
X = "entity.p.x"
Y = "entity.p.y"
S = "entity.p.s"
EX = X + "|ex"
XY = X + "|xy"
YX = Y + "|yx"
SS = S + "|ss"


def first_graph():
    return make_graph(
        [make_node(C, "c"), make_node(X, "x"), make_node(Y, "y")],
        [
            make_edge(EX, X, C, "ex"),
            make_edge(XY, X, Y, "xy"),
            make_edge(YX, Y, X, "yx"),
        ],
    )


def second_graph():
    return make_graph([make_node(S, "s")], [make_edge(SS, S, S, "ss")])


def test_ac_lay_009_cycle_and_self_edge_routes():
    lr1 = erd_layout.layout(first_graph(), direction="LR", column_mode="none")

    assert xy(lr1, X) == (360, 0)
    assert xy(lr1, Y) == (360, 76)
    assert xy(lr1, C) == (0, 38)

    routes1 = field(lr1, "routes")
    assert norm_route(routes1[XY]) == [[600, 18], [620, 18], [620, 94], [600, 94]]
    assert norm_route(routes1[YX]) == [[600, 94], [620, 94], [620, 18], [600, 18]]
    assert norm_route(routes1[EX]) == [[360, 18], [300, 18], [300, 56], [240, 56]]

    lr2 = erd_layout.layout(second_graph(), direction="LR", column_mode="none")
    assert norm_route(field(lr2, "routes")[SS]) == [[240, 9], [280, 9], [280, 27], [240, 27]]

    tb2 = erd_layout.layout(second_graph(), direction="TB", column_mode="none")
    assert norm_route(field(tb2, "routes")[SS]) == [[60, 36], [60, 76], [180, 76], [180, 36]]