# hotdocs-criterion: sha256:a6332c99730bd58660218b3a072cd911241225d871a7fe29ddfa83047d2d10b6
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
        "subject_area": "sales",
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
    edges = [
        make_edge("ca", "p2"),
        make_edge("cb", "p1"),
        make_edge("cc", "p1"),
        make_edge("cc", "p2"),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_ac_lay_003_barycentre_ordering_uncrosses_edges():
    graph = build_graph()
    result = erd_layout.layout(graph, direction="LR")

    positions = field(result, "positions")

    def pos(name):
        return positions["entity.shop." + name]

    for name in ("p1", "p2"):
        assert field(pos(name), "layer") == 0
    for name in ("ca", "cb", "cc"):
        assert field(pos(name), "layer") == 1

    # Layer 0: p1 above p2
    assert field(pos("p1"), "y") < field(pos("p2"), "y")

    # Layer 1 order from top: cb, cc, ca
    assert field(pos("cb"), "y") < field(pos("cc"), "y")
    assert field(pos("cc"), "y") < field(pos("ca"), "y")

    layer1_order = sorted(["ca", "cb", "cc"], key=lambda n: field(pos(n), "y"))
    assert layer1_order == ["cb", "cc", "ca"]