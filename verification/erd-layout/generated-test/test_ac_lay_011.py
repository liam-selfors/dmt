# hotdocs-criterion: sha256:259c92a35a584d91b0c10f2b4810c90237e6397da84b9579e987c2a8c3dd5143
"""AC-LAY-011: a route to a target two or more layers back passes the layer
between on a channel, in LR and in TB (R-LAY-006)."""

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
        "columns": ["x_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def make_graph():
    nodes = [make_node("a"), make_node("b"), make_node("d")]
    edges = [
        make_edge("ba", "b", "a"),
        make_edge("da", "d", "a"),
        make_edge("db", "d", "b"),
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def xy(layout, node_id):
    pos = field(field(layout, "positions"), node_id)
    return (field(pos, "x"), field(pos, "y"))


def route(layout, edge_id):
    r = field(field(layout, "routes"), edge_id)
    return [[p[0], p[1]] for p in r]


def test_node_size_none_mode():
    size = erd_layout.node_size(make_node("a"), "none")
    assert tuple(size) == (240, 36)


def test_lr_channel_route():
    layout = erd_layout.layout(make_graph(), direction="LR", column_mode="none")
    assert xy(layout, "a") == (0, 0)
    assert xy(layout, "b") == (360, 0)
    assert xy(layout, "d") == (720, 0)
    assert route(layout, "da") == [
        [720, 18], [660, 18], [660, 56], [300, 56], [300, 18], [240, 18],
    ]
    assert field(layout, "width") == 960
    assert field(layout, "height") == 56


def test_tb_channel_route():
    layout = erd_layout.layout(make_graph(), direction="TB", column_mode="none")
    assert xy(layout, "a") == (0, 0)
    assert xy(layout, "b") == (0, 156)
    assert xy(layout, "d") == (0, 312)
    assert route(layout, "da") == [
        [120, 312], [120, 252], [260, 252], [260, 96], [120, 96], [120, 36],
    ]
    assert field(layout, "width") == 260
    assert field(layout, "height") == 348