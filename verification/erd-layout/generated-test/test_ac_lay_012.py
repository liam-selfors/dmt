# hotdocs-criterion: sha256:76a1a86a16d2473442ee2dc3e15213ef501aef781781d0e4e4c0f80b87c20de6
"""AC-LAY-012 (covers R-LAY-006): routes avoid foreign node rectangles,
are orthogonal, have no repeated consecutive points and stay in bounds."""

import pytest

import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def node_id(i):
    return "entity.shop.n" + str(i)


def make_column(name):
    return {
        "name": name,
        "type": "bigint",
        "nullable": True,
        "pk": False,
        "fk": False,
        "unique": False,
        "description": "",
        "classification": None,
    }


def make_node(i):
    name = "n" + str(i)
    return {
        "id": node_id(i),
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
        "columns": [make_column("c" + str(k)) for k in range(i % 4)],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(i, j):
    name = "fk_n" + str(i) + "_n" + str(j)
    return {
        "id": node_id(i) + "|" + name,
        "source": node_id(i),
        "target": node_id(j),
        "name": name,
        "columns": ["c0"],
        "referenced_columns": ["c0"],
        "cardinality": "many_to_one",
        "optional": True,
        "mode": None,
        "change": None,
    }


def build_graph():
    nodes = [make_node(i) for i in range(12)]
    edges = []
    for i in range(12):
        for j in range(i):
            if (i * 7 + j * 5) % 3 == 0:
                edges.append(make_edge(i, j))
    edges.append(make_edge(5, 5))
    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def segment_enters_rect(p, q, rect):
    rx, ry, rw, rh = rect
    (x1, y1), (x2, y2) = p, q
    if y1 == y2:
        y = y1
        if not (ry < y < ry + rh):
            return False
        lo, hi = min(x1, x2), max(x1, x2)
        return max(lo, rx) < min(hi, rx + rw)
    if x1 == x2:
        x = x1
        if not (rx < x < rx + rw):
            return False
        lo, hi = min(y1, y2), max(y1, y2)
        return max(lo, ry) < min(hi, ry + rh)
    # Diagonal segments are reported by the orthogonality check.
    return False


@pytest.mark.parametrize("direction", ["LR", "TB"])
def test_ac_lay_012_routes_are_clean(direction):
    graph = build_graph()
    result = erd_layout.layout(graph, direction=direction, column_mode="all")

    positions = field(result, "positions")
    routes = field(result, "routes")
    width = field(result, "width")
    height = field(result, "height")

    rects = {}
    for i in range(12):
        nid = node_id(i)
        pos = positions[nid]
        rects[nid] = (
            field(pos, "x"),
            field(pos, "y"),
            field(pos, "w"),
            field(pos, "h"),
        )

    edges_by_id = {e["id"]: e for e in graph["edges"]}
    for eid in edges_by_id:
        assert eid in routes, "missing route for " + eid

    for eid, raw_points in routes.items():
        assert eid in edges_by_id, "route for unknown edge " + str(eid)
        edge = edges_by_id[eid]
        points = [(p[0], p[1]) for p in raw_points]
        assert len(points) >= 2, eid

        for x, y in points:
            assert 0 <= x <= width, (direction, eid, points, width)
            assert 0 <= y <= height, (direction, eid, points, height)

        own = {edge["source"], edge["target"]}
        for a, b in zip(points, points[1:]):
            assert a != b, (direction, eid, "repeated point", points)
            assert a[0] == b[0] or a[1] == b[1], (
                direction, eid, "non-orthogonal segment", a, b)
            for nid, rect in rects.items():
                if nid in own:
                    continue
                assert not segment_enters_rect(a, b, rect), (
                    direction, eid, "segment", a, b, "crosses", nid, rect)