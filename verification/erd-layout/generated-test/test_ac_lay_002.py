# hotdocs-criterion: sha256:70e76e5314f8a453218bd99291b13a43484b8781272c6f2a56cebf99d9b438bc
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
            {"name": "ref_id", "type": "bigint", "nullable": True,
             "pk": False, "fk": True, "unique": False,
             "description": "", "classification": None},
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _edge(source, target):
    name = "fk_" + source + "_" + target
    return {
        "id": "entity.shop." + source + "|" + name,
        "source": "entity.shop." + source,
        "target": "entity.shop." + target,
        "name": name,
        "columns": ["ref_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": True,
        "mode": None,
        "change": None,
    }


def _graph():
    names = ["a", "b", "c", "d", "x", "y"]
    nodes = sorted([_node(n) for n in names], key=lambda n: n["id"])
    edges = [
        _edge("a", "b"),
        _edge("b", "c"),
        _edge("d", "c"),
        _edge("x", "y"),
        _edge("y", "x"),
        _edge("x", "c"),
    ]
    edges = sorted(edges, key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_ac_lay_002_layers_per_strongly_connected_component():
    result = erd_layout.layout(_graph())
    positions = field(result, "positions")

    def layer(name):
        return field(positions["entity.shop." + name], "layer")

    assert layer("c") == 0
    assert layer("b") == 1
    assert layer("d") == 1
    assert layer("a") == 2
    assert layer("x") == 1
    assert layer("y") == 1