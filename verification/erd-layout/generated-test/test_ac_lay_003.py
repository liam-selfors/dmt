# hotdocs-criterion: sha256:1cf24a725d9731796c308f2c6c5123d8b0b7183aed5b01154fecfed44ced7d86
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_column(name, *, pk=False, fk=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": not pk,
        "pk": pk,
        "fk": fk,
        "unique": False,
        "description": "",
        "classification": None,
    }


def make_node(short, fk_columns):
    columns = [make_column("id", pk=True)]
    for col in fk_columns:
        columns.append(make_column(col, fk=True))
    return {
        "id": "entity.shop." + short,
        "name": short,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + short,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(source_short, target_short):
    name = "fk_" + source_short + "_" + target_short
    return {
        "id": "entity.shop." + source_short + "|" + name,
        "source": "entity.shop." + source_short,
        "target": "entity.shop." + target_short,
        "name": name,
        "columns": [target_short + "_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def make_graph():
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
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_ac_lay_003_barycentre_ordering_uncrosses_edges():
    graph = make_graph()

    # Precondition: id order alone would put ca above cb.
    assert "entity.shop.ca" < "entity.shop.cb"

    result = erd_layout.layout(graph, direction="LR")
    positions = field(result, "positions")

    def pos(short):
        return positions["entity.shop." + short]

    # Layer assignment as given.
    assert field(pos("p1"), "layer") == 0
    assert field(pos("p2"), "layer") == 0
    assert field(pos("ca"), "layer") == 1
    assert field(pos("cb"), "layer") == 1
    assert field(pos("cc"), "layer") == 1

    # Layer 0: p1 above p2.
    assert field(pos("p1"), "y") < field(pos("p2"), "y")

    # Layer 1 order from top: cb, cc, ca.
    layer1 = sorted(["ca", "cb", "cc"], key=lambda s: field(pos(s), "y"))
    assert layer1 == ["cb", "cc", "ca"]
    assert field(pos("cb"), "y") < field(pos("cc"), "y") < field(pos("ca"), "y")