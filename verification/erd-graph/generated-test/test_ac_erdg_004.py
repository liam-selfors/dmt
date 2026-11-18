# hotdocs-criterion: sha256:6705e9098f8a815ac38979107a5bf556598d489533a462d03f941211de6164a0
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


def _node_by_id(graph, node_id):
    matches = [n for n in field(graph, "nodes") if field(n, "id") == node_id]
    assert len(matches) == 1, "expected exactly one node with id " + repr(node_id)
    return matches[0]


def _edge_by_id(graph, edge_id):
    matches = [e for e in field(graph, "edges") if field(e, "id") == edge_id]
    assert len(matches) == 1, "expected exactly one edge with id " + repr(edge_id)
    return matches[0]


def _column(node, name):
    matches = [c for c in field(node, "columns") if field(c, "name") == name]
    assert len(matches) == 1, "expected exactly one column named " + repr(name)
    return matches[0]


def test_ac_erdg_004_defaults_omitted_and_null_fields():
    graph = erd_graph.build_graph(_manifest())

    parent = _node_by_id(graph, "entity.p.parent")
    assert field(parent, "id") == "entity.p.parent"
    assert field(parent, "description") == ""
    assert list(field(parent, "tags")) == []
    parent_id_col = _column(parent, "id")
    assert field(parent_id_col, "nullable") is True
    assert field(parent_id_col, "description") == ""

    child = _node_by_id(graph, "entity.p.child")
    assert field(child, "description") == "Kids"
    assert list(field(child, "tags")) == ["pii"]
    child_pid_col = _column(child, "pid")
    assert field(child_pid_col, "nullable") is False
    assert field(child_pid_col, "description") == "Parent"

    fk_a = _edge_by_id(graph, "entity.p.child|fk_a")
    assert list(field(fk_a, "columns")) == []
    assert list(field(fk_a, "referenced_columns")) == []
    assert field(fk_a, "optional") is False

    fk_b = _edge_by_id(graph, "entity.p.child|fk_b")
    assert list(field(fk_b, "columns")) == ["pid"]
    assert list(field(fk_b, "referenced_columns")) == ["id"]
    assert field(fk_b, "optional") is True