# hotdocs-criterion: sha256:730acdab91ca8c64c19e153a84cbea03d8938d565ef69b18b43ac3fca7a04719
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(name, fk_columns):
    columns = [
        {"name": "id", "type": "bigint", "nullable": False,
         "pk": True, "fk": False, "unique": False,
         "description": "", "classification": None},
    ]
    for col in fk_columns:
        columns.append(
            {"name": col, "type": "bigint", "nullable": False,
             "pk": False, "fk": True, "unique": False,
             "description": "", "classification": None}
        )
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
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(source, target):
    fk_name = "fk_" + source + "_" + target
    return {
        "id": "entity.shop." + source + "|" + fk_name,
        "source": "entity.shop." + source,
        "target": "entity.shop." + target,
        "name": fk_name,
        "columns": [target + "_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def build_graph():
    nodes = [
        make_node("ca", ["p2_id"]),
        make_node("cb", ["p1_id"]),
        make_node("cc", ["p1_id", "p2_id"]),
        make_node("p1", []),
        make_node("p2", []),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges = [
        make_edge("ca", "p2"),
        make_edge("cb", "p1"),
        make_edge("cc", "p1"),
        make_edge("cc", "p2"),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_ac_lay_003_barycentre_sweeps_uncross_edges():
    graph = build_graph()
    # Sanity: id order alone would put ca above cb.
    ids = [n["id"] for n in graph["nodes"]]
    assert ids.index("entity.shop.ca") < ids.index("entity.shop.cb")

    result = erd_layout.layout(graph, direction="LR")
    positions = field(result, "positions")

    def pos(name):
        return positions["entity.shop." + name]

    p1, p2 = pos("p1"), pos("p2")
    ca, cb, cc = pos("ca"), pos("cb"), pos("cc")

    # Layer assignment as described by the criterion.
    assert field(p1, "layer") == 0
    assert field(p2, "layer") == 0
    assert field(ca, "layer") == 1
    assert field(cb, "layer") == 1
    assert field(cc, "layer") == 1

    # LR: nodes in the same layer share x.
    assert field(p1, "x") == field(p2, "x")
    assert field(ca, "x") == field(cb, "x") == field(cc, "x")

    # p1 is above p2.
    assert field(p1, "y") < field(p2, "y")

    # Layer 1 order from top is cb, cc, ca.
    layer1 = sorted(
        [("cb", field(cb, "y")), ("cc", field(cc, "y")), ("ca", field(ca, "y"))],
        key=lambda item: item[1],
    )
    assert [name for name, _ in layer1] == ["cb", "cc", "ca"]
    assert field(cb, "y") < field(cc, "y") < field(ca, "y")