# hotdocs-criterion: sha256:3ef7c844a867193c153241cd219e9c9df4a7045c0318c93614b862fcfa63c8fd
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PKG = "shop"


def _uid(name):
    return "entity." + PKG + "." + name


def _column(name, pk=False, fk=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": False,
        "pk": pk,
        "fk": fk,
        "unique": False,
        "description": "",
        "classification": None,
    }


def _node(name, fk_columns=()):
    columns = [_column("id", pk=True)]
    for col in fk_columns:
        columns.append(_column(col, fk=True))
    return {
        "id": _uid(name),
        "name": name,
        "schema": "core",
        "database": None,
        "package": PKG,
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


def _edge(source, target):
    name = "fk_" + source + "_" + target
    return {
        "id": _uid(source) + "|" + name,
        "source": _uid(source),
        "target": _uid(target),
        "name": name,
        "columns": [target + "_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    nodes = [
        _node("ca", ["p2_id"]),
        _node("cb", ["p1_id"]),
        _node("cc", ["p1_id", "p2_id"]),
        _node("p1"),
        _node("p2"),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges = [
        _edge("ca", "p2"),
        _edge("cb", "p1"),
        _edge("cc", "p1"),
        _edge("cc", "p2"),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": [PKG],
    }


def test_ac_lay_003_barycentre_sweeps_uncross_edges():
    graph = _graph()
    # Sanity: id order alone would put ca above cb.
    assert _uid("ca") < _uid("cb") < _uid("cc")

    result = erd_layout.layout(graph, direction="LR")
    positions = field(result, "positions")

    def pos(name):
        return positions[_uid(name)]

    # Layer assignment as described by the criterion.
    assert field(pos("p1"), "layer") == 0
    assert field(pos("p2"), "layer") == 0
    for name in ("ca", "cb", "cc"):
        assert field(pos(name), "layer") == 1

    # All layer 1 nodes share a column to the right of layer 0 (LR).
    assert field(pos("p1"), "x") == field(pos("p2"), "x")
    assert field(pos("ca"), "x") == field(pos("cb"), "x") == field(pos("cc"), "x")
    assert field(pos("ca"), "x") > field(pos("p1"), "x")

    # p1 is above p2.
    assert field(pos("p1"), "y") < field(pos("p2"), "y")

    # Layer 1 order from top is cb, cc, ca.
    layer1 = sorted(["ca", "cb", "cc"], key=lambda n: field(pos(n), "y"))
    assert layer1 == ["cb", "cc", "ca"]
    assert field(pos("cb"), "y") < field(pos("cc"), "y") < field(pos("ca"), "y")