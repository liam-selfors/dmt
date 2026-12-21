# hotdocs-criterion: sha256:b6188cc5d482a017e8753e03f0fb6e3293cf5edab3c7a2ae49eb7ad3618d5af5
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node(node_id):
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


def _edge(edge_id, source, target):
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


def _as_lists(points):
    return [[int(c) for c in p] for p in points]


def test_ac_lay_007_lr_two_parents_one_child():
    graph = {
        "nodes": [_node("c1"), _node("p1"), _node("p2")],
        "edges": [_edge("e1", "c1", "p1"), _edge("e2", "c1", "p2")],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }

    result = erd_layout.layout(graph, direction="LR", column_mode="none")

    positions = field(result, "positions")
    expected = {
        "p1": (0, 0, 240, 36),
        "p2": (0, 76, 240, 36),
        "c1": (360, 38, 240, 36),
    }
    for node_id, (x, y, w, h) in expected.items():
        pos = positions[node_id]
        assert (
            field(pos, "x"),
            field(pos, "y"),
            field(pos, "w"),
            field(pos, "h"),
        ) == (x, y, w, h), node_id

    assert field(result, "width") == 600
    assert field(result, "height") == 112

    routes = field(result, "routes")
    assert _as_lists(routes["e1"]) == [[360, 56], [300, 56], [300, 18], [240, 18]]
    assert _as_lists(routes["e2"]) == [[360, 56], [300, 56], [300, 94], [240, 94]]