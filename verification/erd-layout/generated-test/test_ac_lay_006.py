# hotdocs-criterion: sha256:2b99e231758d53087328258f8c0cf83b1687027c23b60c980634eb16c2712729
"""AC-LAY-006: edge routes are exactly the 4 integer points of the Routes table."""

import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def _edge(source, target, name, columns, referenced):
    return {
        "id": "entity.shop." + source + "|" + name,
        "source": "entity.shop." + source,
        "target": "entity.shop." + target,
        "name": name,
        "columns": columns,
        "referenced_columns": referenced,
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    nodes = [
        _node("a", [_col("id", pk=True), _col("b_id", fk=True)]),
        _node("b", [_col("id", pk=True)]),
        _node("s", [_col("id", pk=True), _col("parent_id", fk=True)]),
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
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _points(route):
    pts = [list(p) for p in route]
    for p in pts:
        assert len(p) == 2
        assert _is_int(p[0]) and _is_int(p[1]), pts
    return pts


def _pos(positions, uid):
    p = positions[uid]
    return {k: field(p, k) for k in ("x", "y", "w", "h")}


def test_ac_lay_006_lr_routes():
    result = erd_layout.layout(_graph(), direction="LR", column_mode="keys")
    positions = field(result, "positions")
    routes = field(result, "routes")

    a = _pos(positions, "entity.shop.a")
    b = _pos(positions, "entity.shop.b")
    s = _pos(positions, "entity.shop.s")
    assert a["w"] == 240 and b["w"] == 240 and s["w"] == 240

    # a -> b: target b in an earlier layer
    ab = _points(routes["entity.shop.a|fk_a_b"])
    assert len(ab) == 4
    assert ab[0][0] == a["x"]
    assert ab[-1][0] == b["x"] + 240
    assert ab[1][0] == ab[2][0]
    a_cy = a["y"] + a["h"] // 2
    b_cy = b["y"] + b["h"] // 2
    m = (a["x"] + b["x"] + b["w"]) // 2
    assert ab == [[a["x"], a_cy], [m, a_cy], [m, b_cy], [b["x"] + b["w"], b_cy]]

    # s -> s: self-edge
    ss = _points(routes["entity.shop.s|fk_s_s"])
    assert len(ss) == 4
    assert ss[0][0] == s["x"] + 240
    assert ss[-1][0] == s["x"] + 240
    x, y, w, h = s["x"], s["y"], s["w"], s["h"]
    cy = y + h // 2
    assert ss == [
        [x + w, cy - h // 4],
        [x + w + 40, cy - h // 4],
        [x + w + 40, cy + h // 4],
        [x + w, cy + h // 4],
    ]