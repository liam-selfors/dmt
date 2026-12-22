# hotdocs-criterion: sha256:1c15fc473993be7592b6a1bbf1d1c1a06bab3362ef4be558477d503a5c3f351e
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node(name):
    return {
        "id": "entity.shop." + name,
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
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False,
             "pk": True, "fk": False, "unique": False,
             "description": "", "classification": None},
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _edge(source, target):
    sid = "entity.shop." + source
    tid = "entity.shop." + target
    fk_name = "fk_" + source + "_" + target
    return {
        "id": sid + "|" + fk_name,
        "source": sid,
        "target": tid,
        "name": fk_name,
        "columns": [target + "_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    names = ["a", "b", "c", "d", "x", "y"]
    nodes = [_node(n) for n in names]
    for node in nodes:
        name = node["name"]
        targets = {"a": ["b"], "b": ["c"], "d": ["c"],
                   "x": ["y", "c"], "y": ["x"]}.get(name, [])
        for t in targets:
            node["columns"].append(
                {"name": t + "_id", "type": "bigint", "nullable": False,
                 "pk": False, "fk": True, "unique": False,
                 "description": "", "classification": None})
    edges = [
        _edge("a", "b"),
        _edge("b", "c"),
        _edge("d", "c"),
        _edge("x", "y"),
        _edge("y", "x"),
        _edge("x", "c"),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def _layers(result):
    positions = field(result, "positions")
    out = {}
    for name in ["a", "b", "c", "d", "x", "y"]:
        uid = "entity.shop." + name
        assert uid in positions
        out[name] = field(positions[uid], "layer")
    return out


def test_ac_lay_002_layers_per_strongly_connected_component():
    result = erd_layout.layout(_graph())
    layers = _layers(result)
    assert layers["c"] == 0
    assert layers["b"] == 1
    assert layers["d"] == 1
    assert layers["a"] == 2
    assert layers["x"] == 1
    assert layers["y"] == 1


def test_ac_lay_002_layers_same_in_tb_direction():
    result = erd_layout.layout(_graph(), direction="TB", column_mode="all")
    layers = _layers(result)
    assert layers == {"a": 2, "b": 1, "c": 0, "d": 1, "x": 1, "y": 1}