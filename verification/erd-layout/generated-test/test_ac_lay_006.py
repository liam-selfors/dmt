# hotdocs-criterion: sha256:edb9427c8f6c61e4badb79feb34d63925d8e07cec8e10062b4ee06ad2389768d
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
        "subject_area": "sales",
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
        _edge("s", "s", "fk_s_s", ["parent_id"], ["id"]),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _points(route):
    pts = [list(p) for p in route]
    for p in pts:
        assert len(p) == 2
        assert _is_int(p[0]) and _is_int(p[1]), p
    return pts


def test_ac_lay_006_lr_routes():
    result = erd_layout.layout(_graph(), direction="LR", column_mode="keys")
    positions = field(result, "positions")
    routes = field(result, "routes")

    a = positions["entity.shop.a"]
    b = positions["entity.shop.b"]
    s = positions["entity.shop.s"]

    ab = _points(routes["entity.shop.a|fk_a_b"])
    assert len(ab) == 4
    assert ab[0][0] == field(a, "x")
    assert ab[3][0] == field(b, "x") + 240
    assert ab[1][0] == ab[2][0]

    ss = _points(routes["entity.shop.s|fk_s_s"])
    assert len(ss) == 4
    assert ss[0][0] == field(s, "x") + 240
    assert ss[3][0] == field(s, "x") + 240