# hotdocs-criterion: sha256:a0633707db81e3e766510f0cb8ce9cf77e9a36ff2677b0b5635087f4f68c2539
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(node_id, name):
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
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False,
             "pk": True, "fk": False, "unique": False,
             "description": "", "classification": None},
            {"name": "label", "type": "text", "nullable": True,
             "pk": False, "fk": False, "unique": False,
             "description": "", "classification": None},
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(edge_id, source, target, name):
    return {
        "id": edge_id,
        "source": source,
        "target": target,
        "name": name,
        "columns": [target + "_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def make_graph():
    nodes = [make_node("c1", "c1"), make_node("p1", "p1"), make_node("p2", "p2")]
    edges = [
        make_edge("e1", "c1", "p1", "fk_c1_p1"),
        make_edge("e2", "c1", "p2", "fk_c1_p2"),
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def to_points(route):
    return [[int(p[0]), int(p[1])] for p in route]


def test_ac_lay_008_tb_layout_column_mode_none():
    result = erd_layout.layout(make_graph(), direction="TB", column_mode="none")

    positions = field(result, "positions")
    expected_positions = {"p1": (0, 0), "p2": (280, 0), "c1": (140, 156)}
    for node_id, (x, y) in expected_positions.items():
        pos = positions[node_id]
        assert (field(pos, "x"), field(pos, "y")) == (x, y), node_id

    assert field(result, "width") == 520
    assert field(result, "height") == 192

    routes = field(result, "routes")
    assert to_points(routes["e1"]) == [[260, 156], [260, 96], [120, 96], [120, 36]]
    assert to_points(routes["e2"]) == [[260, 156], [260, 96], [400, 96], [400, 36]]