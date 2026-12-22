# hotdocs-criterion: sha256:142516960fba223c658599a6d6553850a49bd96f9c98a5dc623ca95f65500b4e
"""AC-LAY-006: LR edge routes follow the Routes table of Layout.md.

Given the LR layout of a referencing b and a self-referencing node s
When the routes are inspected
Then the a->b route has 4 integer points starting on a left side x = a.x
and ending at b.x + 240, the two middle points share x, and the s route
has 4 points starting and ending at x = s.x + 240.

Note: every node height is 36 + 18 * n, always even, so two single-node
layers centre on the same cy and the a->b route would collapse to a
straight line (a repeated point is left out). The fixture therefore also
lets a reference a second node c, which shares b's layer, so that a.cy and
b.cy differ and the a->b route keeps its four points.
"""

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


def make_edge(source, target, name, columns):
    return {
        "id": "entity.shop." + source + "|" + name,
        "source": "entity.shop." + source,
        "target": "entity.shop." + target,
        "name": name,
        "columns": columns,
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


A = "entity.shop.a"
B = "entity.shop.b"
C = "entity.shop.c"
S = "entity.shop.s"
E_AB = A + "|fk_a_b"
E_AC = A + "|fk_a_c"
E_SS = S + "|fk_s_parent"


def build_graph():
    nodes = [
        make_node("a", [
            make_column("id", pk=True),
            make_column("b_id", fk=True),
            make_column("c_id", fk=True),
        ]),
        make_node("b", [make_column("id", pk=True)]),
        make_node("c", [make_column("id", pk=True)]),
        make_node("s", [
            make_column("id", pk=True),
            make_column("parent_id", fk=True),
        ]),
    ]
    edges = [
        make_edge("a", "b", "fk_a_b", ["b_id"]),
        make_edge("a", "c", "fk_a_c", ["c_id"]),
        make_edge("s", "s", "fk_s_parent", ["parent_id"]),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def rect(positions, node_id):
    p = positions[node_id]
    return (field(p, "x"), field(p, "y"), field(p, "w"), field(p, "h"))


def as_points(route):
    return [[pt[0], pt[1]] for pt in route]


def dedupe(points):
    out = []
    for pt in points:
        if not out or out[-1] != pt:
            out.append(pt)
    return out


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def segment_crosses_rect(p, q, r):
    x, y, w, h = r
    (x1, y1), (x2, y2) = p, q
    if y1 == y2:
        lo, hi = min(x1, x2), max(x1, x2)
        return y < y1 < y + h and lo < x + w and hi > x
    if x1 == x2:
        lo, hi = min(y1, y2), max(y1, y2)
        return x < x1 < x + w and lo < y + h and hi > y
    return False


def test_ac_lay_006_lr_routes():
    result = erd_layout.layout(build_graph(), direction="LR", column_mode="keys")
    positions = field(result, "positions")
    routes = field(result, "routes")

    ax, ay, aw, ah = rect(positions, A)
    bx, by, bw, bh = rect(positions, B)
    sx, sy, sw, sh = rect(positions, S)
    assert aw == 240 and bw == 240 and sw == 240

    # a -> b: LR, target in the layer before.
    ab = as_points(routes[E_AB])
    assert len(ab) == 4, ab
    for pt in ab:
        assert len(pt) == 2
        assert is_int(pt[0]) and is_int(pt[1]), ab
    assert ab[0][0] == ax
    assert ab[-1][0] == bx + 240
    assert ab[1][0] == ab[2][0]

    a_cy = ay + ah // 2
    b_cy = by + bh // 2
    m = ax - 60
    expected_ab = dedupe([[ax, a_cy], [m, a_cy], [m, b_cy], [bx + bw, b_cy]])
    assert ab == expected_ab

    # The a->b route crosses no rectangle other than a's and b's.
    for other in (C, S):
        r = rect(positions, other)
        for i in range(len(ab) - 1):
            assert not segment_crosses_rect(ab[i], ab[i + 1], r), (other, ab)

    # s -> s: LR self-edge.
    ss = as_points(routes[E_SS])
    assert len(ss) == 4, ss
    for pt in ss:
        assert len(pt) == 2
        assert is_int(pt[0]) and is_int(pt[1]), ss
    assert ss[0][0] == sx + 240
    assert ss[-1][0] == sx + 240

    s_cy = sy + sh // 2
    expected_ss = [
        [sx + sw, s_cy - sh // 4],
        [sx + sw + 40, s_cy - sh // 4],
        [sx + sw + 40, s_cy + sh // 4],
        [sx + sw, s_cy + sh // 4],
    ]
    assert ss == expected_ss