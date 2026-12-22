# hotdocs-criterion: sha256:4e600f0832444fa99ba54188ccabbdf8f895c89d63f9305ec7ee332ecf9ac3e4
"""AC-LAY-007: LR placement of two parents and one child with no columns shown."""

import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node(node_id, name):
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


def _edge(edge_id, source, target):
    return {
        "id": edge_id,
        "source": source,
        "target": target,
        "name": edge_id,
        "columns": [],
        "referenced_columns": [],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    return {
        "nodes": [_node("c1", "c1"), _node("p1", "p1"), _node("p2", "p2")],
        "edges": [_edge("e1", "c1", "p1"), _edge("e2", "c1", "p2")],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def _as_list(points):
    return [[int(p[0]), int(p[1])] for p in points]


def test_ac_lay_007_lr_placement_and_routes():
    result = erd_layout.layout(_graph(), direction="LR", column_mode="none")

    positions = field(result, "positions")
    expected = {
        "p1": (0, 0, 240, 36),
        "p2": (0, 76, 240, 36),
        "c1": (360, 38, 240, 36),
    }
    assert set(positions.keys()) == set(expected.keys())
    for node_id, (x, y, w, h) in expected.items():
        pos = positions[node_id]
        actual = (field(pos, "x"), field(pos, "y"), field(pos, "w"), field(pos, "h"))
        assert actual == (x, y, w, h), (node_id, actual)

    assert field(result, "width") == 600
    assert field(result, "height") == 112

    routes = field(result, "routes")
    assert set(routes.keys()) == {"e1", "e2"}
    assert _as_list(routes["e1"]) == [[360, 56], [300, 56], [300, 18], [240, 18]]
    assert _as_list(routes["e2"]) == [[360, 56], [300, 56], [300, 94], [240, 94]]