# hotdocs-criterion: sha256:b8a53005f852c09bbb02e2d466d7538690cd8e3c2bcaa0394098abaeb76e0e03
"""AC-LAY-005: layer placement in LR and TB with column_mode none."""

import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


A_ID = "entity.shop.a"
B_ID = "entity.shop.b"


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


def _node(uid, name, columns):
    return {
        "id": uid,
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


def _graph():
    a = _node(
        A_ID,
        "a",
        [_column("id", pk=True), _column("b_id", fk=True)],
    )
    b = _node(B_ID, "b", [_column("id", pk=True)])
    edge = {
        "id": A_ID + "|fk_a_b",
        "source": A_ID,
        "target": B_ID,
        "name": "fk_a_b",
        "columns": ["b_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }
    return {
        "nodes": [a, b],
        "edges": [edge],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_lr_placement():
    result = erd_layout.layout(_graph(), direction="LR", column_mode="none")
    positions = field(result, "positions")
    pos_a = positions[A_ID]
    pos_b = positions[B_ID]
    assert field(pos_b, "x") == 0
    assert field(pos_a, "x") == 360
    assert field(result, "width") == 600


def test_tb_placement():
    result = erd_layout.layout(_graph(), direction="TB", column_mode="none")
    positions = field(result, "positions")
    pos_a = positions[A_ID]
    pos_b = positions[B_ID]
    assert field(pos_b, "y") == 0
    assert field(pos_a, "y") == 156