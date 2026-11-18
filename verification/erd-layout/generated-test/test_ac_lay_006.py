# hotdocs-criterion: sha256:53184b886542ec8cc3aa28f32d287d59c1ba88543d9a6acc0d832c20b326c225
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_column(name, type_, *, pk=False, fk=False, unique=False, nullable=True):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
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
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(source, target, name, columns, referenced_columns):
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


def make_graph():
    a = make_node(
        "a",
        [
            make_column("id", "bigint", pk=True, nullable=False),
            make_column("b_id", "bigint", fk=True, nullable=False),
        ],
    )
    b = make_node("b", [make_column("id", "bigint", pk=True, nullable=False)])
    s = make_node(
        "s",
        [
            make_column("id", "bigint", pk=True, nullable=False),
            make_column("parent_id", "bigint", fk=True),
        ],
    )
    edges = [
        make_edge("a", "b", "fk_a_b", ["b_id"], ["id"]),
        make_edge("s", "s", "fk_s_parent", ["parent_id"], ["id"]),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": sorted([a, b, s], key=lambda n: n["id"]),
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def as_points(route):
    pts = [list(p) for p in route]
    for p in pts:
        assert len(p) == 2
        assert is_int(p[0]) and is_int(p[1]), pts
    return pts


def geom(positions, node_id):
    pos = positions[node_id]
    x = field(pos, "x")
    y = field(pos, "y")
    w = field(pos, "w")
    h = field(pos, "h")
    return x, y, w, h


def test_ac_lay_006_lr_routes():
    result = erd_layout.layout(make_graph(), direction="LR", column_mode="keys")
    positions = field(result, "positions")
    routes = field(result, "routes")

    ax, ay, aw, ah = geom(positions, "entity.shop.a")
    bx, by, bw, bh = geom(positions, "entity.shop.b")
    sx, sy, sw, sh = geom(positions, "entity.shop.s")
    assert aw == 240 and bw == 240 and sw == 240

    # a -> b: target b is in an earlier layer
    ab = as_points(routes["entity.shop.a|fk_a_b"])
    assert len(ab) == 4
    assert ab[0][0] == ax
    assert ab[3][0] == bx + 240
    assert ab[1][0] == ab[2][0]
    a_cy = ay + ah // 2
    b_cy = by + bh // 2
    m = (ax + bx + bw) // 2
    assert ab == [[ax, a_cy], [m, a_cy], [m, b_cy], [bx + bw, b_cy]]

    # s -> s: self-edge
    ss = as_points(routes["entity.shop.s|fk_s_parent"])
    assert len(ss) == 4
    assert ss[0][0] == sx + 240
    assert ss[3][0] == sx + 240
    s_cy = sy + sh // 2
    q = sh // 4
    assert ss == [
        [sx + sw, s_cy - q],
        [sx + sw + 40, s_cy - q],
        [sx + sw + 40, s_cy + q],
        [sx + sw, s_cy + q],
    ]