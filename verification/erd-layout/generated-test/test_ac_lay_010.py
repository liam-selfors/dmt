# hotdocs-criterion: sha256:3bf0d07c7092a483c1c6169fc7e9872ec67092e3969bce3b598066cfe554838a
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(node_id):
    return {
        "id": node_id,
        "name": node_id,
        "schema": "core",
        "database": None,
        "package": "p",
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
            {"name": "other_id", "type": "bigint", "nullable": True,
             "pk": False, "fk": True, "unique": False,
             "description": "", "classification": None},
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(name, source, target):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": ["other_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": True,
        "mode": None,
        "change": None,
    }


def make_graph(node_ids, edges):
    nodes = sorted((make_node(n) for n in node_ids), key=lambda n: n["id"])
    edge_list = sorted((make_edge(*e) for e in edges), key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edge_list,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["p"],
    }


def test_self_edge_bounds_lr_and_tb():
    graph = make_graph(["s"], [("ss", "s", "s")])
    lr = erd_layout.layout(graph, direction="LR", column_mode="none")
    assert field(lr, "width") == 280
    assert field(lr, "height") == 36
    tb = erd_layout.layout(graph, direction="TB", column_mode="none")
    assert field(tb, "width") == 240
    assert field(tb, "height") == 76


def test_cycle_graph_bounds_lr():
    graph = make_graph(
        ["c", "x", "y"],
        [("ex", "x", "c"), ("xy", "x", "y"), ("yx", "y", "x")],
    )
    lr = erd_layout.layout(graph, direction="LR", column_mode="none")
    assert field(lr, "width") == 620
    assert field(lr, "height") == 112


def test_two_components_stacked_lr():
    graph = make_graph(["s", "z"], [("ss", "s", "s")])
    lr = erd_layout.layout(graph, direction="LR", column_mode="none")
    positions = field(lr, "positions")
    s = positions["s"]
    z = positions["z"]
    assert (field(s, "x"), field(s, "y")) == (0, 0)
    assert (field(z, "x"), field(z, "y")) == (0, 116)
    assert field(lr, "width") == 280
    assert field(lr, "height") == 152