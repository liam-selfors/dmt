# hotdocs-criterion: sha256:869f732027ea0d3150ee4ea517e3de50a699c5e5977c1afa6752400a3ae3e2cd
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(name):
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


def make_edge(source, target):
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


def make_graph():
    names = ["a", "b", "c", "d", "x", "y"]
    nodes = [make_node(n) for n in sorted(names)]
    edges = [
        make_edge("a", "b"),
        make_edge("b", "c"),
        make_edge("d", "c"),
        make_edge("x", "y"),
        make_edge("y", "x"),
        make_edge("x", "c"),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_ac_lay_002_layers_per_strongly_connected_component():
    graph = make_graph()
    result = erd_layout.layout(graph)
    positions = field(result, "positions")

    def layer(name):
        return field(positions["entity.shop." + name], "layer")

    assert layer("c") == 0
    assert layer("b") == 1
    assert layer("d") == 1
    assert layer("a") == 2
    assert layer("x") == 1
    assert layer("y") == 1