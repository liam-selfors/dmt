# hotdocs-criterion: sha256:95c77e3d9ccecd10e69891ffe182829d701f796ff6bcd1ae495dc876d1d07f56
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node(node_id, name, columns):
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


def _col(name, pk=False, fk=False, unique=False):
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


def _edge(edge_id, source, target, column):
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


def _graph():
    return {
        "nodes": [
            _node("c1", "c1", [
                _col("id", pk=True),
                _col("p1_id", fk=True),
                _col("p2_id", fk=True),
                _col("note"),
            ]),
            _node("p1", "p1", [_col("id", pk=True), _col("label")]),
            _node("p2", "p2", [_col("id", pk=True), _col("label")]),
        ],
        "edges": [
            _edge("e1", "c1", "p1", "p1_id"),
            _edge("e2", "c1", "p2", "p2_id"),
        ],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def _points(route):
    return [[int(p[0]), int(p[1])] for p in route]


def test_ac_lay_008_tb_column_mode_none():
    result = erd_layout.layout(_graph(), direction="TB", column_mode="none")

    positions = field(result, "positions")
    expected = {"p1": (0, 0), "p2": (280, 0), "c1": (140, 156)}
    for node_id, (x, y) in expected.items():
        pos = positions[node_id]
        assert field(pos, "x") == x, node_id
        assert field(pos, "y") == y, node_id

    assert field(result, "width") == 520
    assert field(result, "height") == 192

    routes = field(result, "routes")
    assert _points(routes["e1"]) == [[260, 156], [260, 96], [120, 96], [120, 36]]
    assert _points(routes["e2"]) == [[260, 156], [260, 96], [400, 96], [400, 36]]