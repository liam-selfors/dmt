# hotdocs-criterion: sha256:331e1f735538038a7a958092b2d20af29dca9a608f0d1a19d811d4dd4a274f17
"""AC-ERDG-004: build_graph defaults omitted/null optional fields like manifest-types."""

import erd_graph


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest():
    parent = {
        "resource_type": "entity",
        "name": "parent",
        "schema": "core",
        "package": "p",
        "description": None,
        "tags": None,
        "columns": [{"name": "id", "type": "bigint", "description": None}],
    }
    child = {
        "unique_id": "entity.p.child",
        "resource_type": "entity",
        "name": "child",
        "schema": "core",
        "package": "p",
        "description": "Kids",
        "tags": ["pii"],
        "columns": [
            {
                "name": "pid",
                "type": "bigint",
                "nullable": False,
                "description": "Parent",
            }
        ],
        "foreign_keys": [
            {
                "name": "fk_a",
                "ref_unique_id": "entity.p.parent",
                "columns": None,
                "referenced_columns": None,
            },
            {
                "name": "fk_b",
                "ref_unique_id": "entity.p.parent",
                "columns": ["pid"],
                "referenced_columns": ["id"],
                "optional": True,
            },
        ],
    }
    return {"nodes": {"entity.p.parent": parent, "entity.p.child": child}}


def _by_id(items, ident):
    matches = [item for item in items if field(item, "id") == ident]
    assert len(matches) == 1, "expected exactly one item with id " + repr(ident)
    return matches[0]


def _column(node, name):
    matches = [c for c in field(node, "columns") if field(c, "name") == name]
    assert len(matches) == 1, "expected exactly one column named " + repr(name)
    return matches[0]


def test_ac_erdg_004_defaults_for_omitted_and_null_fields():
    graph = erd_graph.build_graph(_manifest())

    nodes = list(field(graph, "nodes"))
    edges = list(field(graph, "edges"))

    parent = _by_id(nodes, "entity.p.parent")
    assert field(parent, "id") == "entity.p.parent"
    assert field(parent, "description") == ""
    assert list(field(parent, "tags")) == []
    parent_id_col = _column(parent, "id")
    assert field(parent_id_col, "nullable") is True
    assert field(parent_id_col, "description") == ""

    child = _by_id(nodes, "entity.p.child")
    assert field(child, "description") == "Kids"
    assert list(field(child, "tags")) == ["pii"]
    child_pid_col = _column(child, "pid")
    assert field(child_pid_col, "nullable") is False
    assert field(child_pid_col, "description") == "Parent"

    fk_a = _by_id(edges, "entity.p.child|fk_a")
    assert list(field(fk_a, "columns")) == []
    assert list(field(fk_a, "referenced_columns")) == []
    assert field(fk_a, "optional") is False

    fk_b = _by_id(edges, "entity.p.child|fk_b")
    assert list(field(fk_b, "columns")) == ["pid"]
    assert list(field(fk_b, "referenced_columns")) == ["id"]
    assert field(fk_b, "optional") is True