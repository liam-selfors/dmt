# hotdocs-criterion: sha256:f1164115c73e666c1f2eee1015fa559fdfc7a6421f7f4e0ea00f227a4810ad90
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, pk=False, fk=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": not pk,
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


def _edge(source, target, name, columns, referenced_columns):
    return {
        "id": "entity.shop." + source + "|" + name,
        "source": "entity.shop." + source,
        "target": "entity.shop." + target,
        "name": name,
        "columns": columns,
        "referenced_columns": referenced_columns,
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    nodes = [
        _node("a", [_column("id", pk=True), _column("b_id", fk=True)]),
        _node("b", [_column("id", pk=True)]),
        _node("s", [_column("id", pk=True), _column("parent_id", fk=True)]),
    ]
    edges = [
        _edge("a", "b", "fk_a_b", ["b_id"], ["id"]),
        _edge("s", "s", "fk_s_parent", ["parent_id"], ["id"]),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _point(p):
    p = list(p)
    assert len(p) == 2
    assert _is_int(p[0]) and _is_int(p[1])
    return p


def test_ac_lay_006_lr_routes_shape():
    result = erd_layout.layout(_graph(), direction="LR", column_mode="keys")

    positions = field(result, "positions")
    routes = field(result, "routes")

    pos_a = positions["entity.shop.a"]
    pos_b = positions["entity.shop.b"]
    pos_s = positions["entity.shop.s"]
    a_x = field(pos_a, "x")
    b_x = field(pos_b, "x")
    s_x = field(pos_s, "x")

    ab = [_point(p) for p in routes["entity.shop.a|fk_a_b"]]
    assert len(ab) == 4
    assert ab[0][0] == a_x
    assert ab[3][0] == b_x + 240
    assert ab[1][0] == ab[2][0]

    ss = [_point(p) for p in routes["entity.shop.s|fk_s_parent"]]
    assert len(ss) == 4
    assert ss[0][0] == s_x + 240
    assert ss[3][0] == s_x + 240