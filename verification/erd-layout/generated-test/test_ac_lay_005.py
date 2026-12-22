# hotdocs-criterion: sha256:59f678057efb64280a85d978b379a14ce38e7ce1d23ef30b3f0a4980a5a5783b
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_column(name, pk=False, fk=False):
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


def make_node(name, columns):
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


def make_graph():
    node_a = make_node("a", [make_column("id", pk=True), make_column("b_id", fk=True)])
    node_b = make_node("b", [make_column("id", pk=True)])
    edge = {
        "id": "entity.shop.a|fk_a_b",
        "source": "entity.shop.a",
        "target": "entity.shop.b",
        "name": "fk_a_b",
        "columns": ["b_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }
    return {
        "nodes": [node_a, node_b],
        "edges": [edge],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


A = "entity.shop.a"
B = "entity.shop.b"


def test_ac_lay_005_lr_placement():
    result = erd_layout.layout(make_graph(), direction="LR", column_mode="none")
    positions = field(result, "positions")
    pos_a = positions[A]
    pos_b = positions[B]
    assert field(pos_b, "layer") == 0
    assert field(pos_a, "layer") == 1
    assert field(pos_b, "x") == 0
    assert field(pos_a, "x") == 360
    assert field(result, "width") == 600


def test_ac_lay_005_tb_placement():
    result = erd_layout.layout(make_graph(), direction="TB", column_mode="none")
    positions = field(result, "positions")
    pos_a = positions[A]
    pos_b = positions[B]
    assert field(pos_b, "layer") == 0
    assert field(pos_a, "layer") == 1
    assert field(pos_b, "y") == 0
    assert field(pos_a, "y") == 156