# hotdocs-criterion: sha256:e6470a95f998fe10d30c4602f1a1fdce870102f524a6f65fa8bc8c8439b4217f
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


A_ID = "entity.shop.a"
B_ID = "entity.shop.b"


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


def make_column(name, pk=False, fk=False, unique=False, nullable=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": nullable,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": None,
    }


def make_graph():
    a = make_node(
        A_ID,
        "a",
        [
            make_column("id", pk=True),
            make_column("b_id", fk=True),
            make_column("note", nullable=True),
        ],
    )
    b = make_node(
        B_ID,
        "b",
        [
            make_column("id", pk=True),
            make_column("label", nullable=True),
        ],
    )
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


def test_ac_lay_005_lr_and_tb_placement():
    graph = make_graph()

    lr = erd_layout.layout(graph, direction="LR", column_mode="none")
    lr_positions = field(lr, "positions")
    b_lr = lr_positions[B_ID]
    a_lr = lr_positions[A_ID]
    assert field(b_lr, "layer") == 0
    assert field(a_lr, "layer") == 1
    assert field(b_lr, "x") == 0
    assert field(a_lr, "x") == 360
    assert field(lr, "width") == 600

    tb = erd_layout.layout(graph, direction="TB", column_mode="none")
    tb_positions = field(tb, "positions")
    b_tb = tb_positions[B_ID]
    a_tb = tb_positions[A_ID]
    assert field(b_tb, "layer") == 0
    assert field(a_tb, "layer") == 1
    assert field(b_tb, "y") == 0
    assert field(a_tb, "y") == 156