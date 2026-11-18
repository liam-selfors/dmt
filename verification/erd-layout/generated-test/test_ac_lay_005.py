# hotdocs-criterion: sha256:463736f95318f312eddad3157c75a395968af69c2b0b901d0d5b21ec64d46edf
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
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "pk": True,
                "fk": False,
                "unique": False,
                "description": "",
                "classification": None,
            },
            {
                "name": "note",
                "type": "text",
                "nullable": True,
                "pk": False,
                "fk": False,
                "unique": False,
                "description": "",
                "classification": None,
            },
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_graph():
    a = make_node("a")
    b = make_node("b")
    a["columns"].append(
        {
            "name": "b_id",
            "type": "bigint",
            "nullable": False,
            "pk": False,
            "fk": True,
            "unique": False,
            "description": "",
            "classification": None,
        }
    )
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
        "nodes": [a, b],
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