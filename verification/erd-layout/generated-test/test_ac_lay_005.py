# hotdocs-criterion: sha256:eeadbc1744f53a92fbacc1ec47cbe4fb128623a73b51288cfec808bdac91d1c7
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(node_id, name, columns):
    return {
        "id": node_id,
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


def make_graph():
    a_id = "entity.shop.a"
    b_id = "entity.shop.b"
    node_a = make_node(
        a_id,
        "a",
        [make_column("id", pk=True), make_column("b_id", fk=True)],
    )
    node_b = make_node(b_id, "b", [make_column("id", pk=True)])
    edge = {
        "id": a_id + "|fk_a_b",
        "source": a_id,
        "target": b_id,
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
    }, a_id, b_id


def test_ac_lay_005_placement_lr_and_tb():
    graph, a_id, b_id = make_graph()

    lr = erd_layout.layout(graph, direction="LR", column_mode="none")
    lr_positions = field(lr, "positions")
    lr_a = lr_positions[a_id]
    lr_b = lr_positions[b_id]
    assert field(lr_b, "layer") == 0
    assert field(lr_a, "layer") == 1
    assert field(lr_b, "x") == 0
    assert field(lr_a, "x") == 360
    assert field(lr, "width") == 600

    graph, a_id, b_id = make_graph()
    tb = erd_layout.layout(graph, direction="TB", column_mode="none")
    tb_positions = field(tb, "positions")
    tb_a = tb_positions[a_id]
    tb_b = tb_positions[b_id]
    assert field(tb_b, "layer") == 0
    assert field(tb_a, "layer") == 1
    assert field(tb_b, "y") == 0
    assert field(tb_a, "y") == 156