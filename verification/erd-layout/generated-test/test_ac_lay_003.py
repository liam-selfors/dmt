# hotdocs-criterion: sha256:b7f233c57d5be5f67efd0c365813bdaeb39fbfc9e9235cc21e9704faaba42141
"""AC-LAY-003: barycentre sweeps reorder layer nodes so edges do not cross."""

import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, *, pk=False, fk=False):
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


def _node(name, columns):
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


def _edge(source, target, fk_column):
    name = "fk_" + source + "_" + target
    return {
        "id": "entity.shop." + source + "|" + name,
        "source": "entity.shop." + source,
        "target": "entity.shop." + target,
        "name": name,
        "columns": [fk_column],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    nodes = [
        _node("ca", [_column("id", pk=True), _column("p2_id", fk=True)]),
        _node("cb", [_column("id", pk=True), _column("p1_id", fk=True)]),
        _node(
            "cc",
            [
                _column("id", pk=True),
                _column("p1_id", fk=True),
                _column("p2_id", fk=True),
            ],
        ),
        _node("p1", [_column("id", pk=True)]),
        _node("p2", [_column("id", pk=True)]),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges = [
        _edge("ca", "p2", "p2_id"),
        _edge("cb", "p1", "p1_id"),
        _edge("cc", "p1", "p1_id"),
        _edge("cc", "p2", "p2_id"),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_ac_lay_003_barycentre_order_uncrosses_edges():
    result = erd_layout.layout(_graph(), direction="LR")
    positions = field(result, "positions")

    def pos(name):
        return positions["entity.shop." + name]

    p1, p2 = pos("p1"), pos("p2")
    ca, cb, cc = pos("ca"), pos("cb"), pos("cc")

    # Layer assignment as given.
    assert field(p1, "layer") == 0
    assert field(p2, "layer") == 0
    assert field(ca, "layer") == 1
    assert field(cb, "layer") == 1
    assert field(cc, "layer") == 1

    # Same layer shares one x in LR.
    assert field(p1, "x") == field(p2, "x")
    assert field(ca, "x") == field(cb, "x") == field(cc, "x")

    # p1 is above p2.
    assert field(p1, "y") < field(p2, "y")

    # Layer 1 order from top: cb, cc, ca.
    assert field(cb, "y") < field(cc, "y") < field(ca, "y")