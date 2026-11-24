# hotdocs-criterion: sha256:9338921c2ec32ca24c001eaae098d8f1d73bc590064567e1844fcef8a2c39406
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_column(name, pk=False, fk=False, unique=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": not pk,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": None,
    }


def make_node(node_id, columns):
    return {
        "id": node_id,
        "name": node_id,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + node_id,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(edge_id, source, target, column):
    return {
        "id": edge_id,
        "source": source,
        "target": target,
        "name": edge_id,
        "columns": [column],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def build_graph():
    nodes = [
        make_node(
            "c1",
            [
                make_column("id", pk=True),
                make_column("p1_id", fk=True),
                make_column("p2_id", fk=True),
                make_column("note"),
            ],
        ),
        make_node("p1", [make_column("id", pk=True), make_column("label")]),
        make_node("p2", [make_column("id", pk=True), make_column("label")]),
    ]
    edges = [
        make_edge("e1", "c1", "p1", "p1_id"),
        make_edge("e2", "c1", "p2", "p2_id"),
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def as_points(route):
    return [[int(p[0]), int(p[1])] for p in route]


def test_ac_lay_008_tb_column_mode_none():
    graph = build_graph()
    result = erd_layout.layout(graph, direction="TB", column_mode="none")

    positions = field(result, "positions")
    expected_xy = {"p1": (0, 0), "p2": (280, 0), "c1": (140, 156)}
    for node_id, (x, y) in expected_xy.items():
        pos = positions[node_id]
        assert (field(pos, "x"), field(pos, "y")) == (x, y), node_id
        assert field(pos, "w") == 240
        assert field(pos, "h") == 36

    assert field(result, "width") == 520
    assert field(result, "height") == 192

    routes = field(result, "routes")
    assert as_points(routes["e1"]) == [[260, 156], [260, 96], [120, 96], [120, 36]]
    assert as_points(routes["e2"]) == [[260, 156], [260, 96], [400, 96], [400, 36]]