# hotdocs-criterion: sha256:6f27d7ee37b03cfaf8e2cbdeeeef0c7bf55378e1918742a1dedb7afc5b0b258c
"""AC-ERDG-004: build_graph defaults omitted/null optional fields like manifest-types."""

import erd_graph


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest():
    return {
        "nodes": {
            "entity.p.parent": {
                "resource_type": "entity",
                "name": "parent",
                "schema": "core",
                "package": "p",
                "description": None,
                "tags": None,
                "columns": [
                    {"name": "id", "type": "bigint", "description": None},
                ],
            },
            "entity.p.child": {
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
                    },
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
            },
        }
    }


def _by_id(items, ident):
    matches = [item for item in items if field(item, "id") == ident]
    assert len(matches) == 1, "expected exactly one item with id " + repr(ident)
    return matches[0]


def _column(node, name):
    matches = [c for c in field(node, "columns") if field(c, "name") == name]
    assert len(matches) == 1, "expected exactly one column named " + repr(name)
    return matches[0]


def _graph():
    return erd_graph.build_graph(_manifest())


def test_parent_node_defaults():
    graph = _graph()
    parent = _by_id(list(field(graph, "nodes")), "entity.p.parent")
    assert field(parent, "id") == "entity.p.parent"
    assert field(parent, "description") == ""
    assert list(field(parent, "tags")) == []
    col = _column(parent, "id")
    assert field(col, "nullable") is True
    assert field(col, "description") == ""


def test_child_node_given_values_kept():
    graph = _graph()
    child = _by_id(list(field(graph, "nodes")), "entity.p.child")
    assert field(child, "description") == "Kids"
    assert list(field(child, "tags")) == ["pii"]
    col = _column(child, "pid")
    assert field(col, "nullable") is False
    assert field(col, "description") == "Parent"


def test_edge_fk_a_defaults():
    graph = _graph()
    edge = _by_id(list(field(graph, "edges")), "entity.p.child|fk_a")
    assert list(field(edge, "columns")) == []
    assert list(field(edge, "referenced_columns")) == []
    assert field(edge, "optional") is False


def test_edge_fk_b_given_values_kept():
    graph = _graph()
    edge = _by_id(list(field(graph, "edges")), "entity.p.child|fk_b")
    assert list(field(edge, "columns")) == ["pid"]
    assert list(field(edge, "referenced_columns")) == ["id"]
    assert field(edge, "optional") is True