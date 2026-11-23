# hotdocs-criterion: sha256:73cc3e938ed2da2a98cd35ab3fd774c9ee0e60124b2e2367df4d320c7c5c0e09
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


def test_ac_erdg_004_missing_and_null_fields_default_like_manifest_types():
    graph = erd_graph.build_graph(_manifest())

    # Parent: id from manifest key, null description/tags defaulted
    parent = _node_by_id(graph, "entity.p.parent")
    assert field(parent, "id") == "entity.p.parent"
    assert field(parent, "description") == ""
    assert list(field(parent, "tags")) == []
    parent_id_col = _column(parent, "id")
    assert field(parent_id_col, "nullable") is True
    assert field(parent_id_col, "description") == ""

    # Child: given values kept
    child = _node_by_id(graph, "entity.p.child")
    assert field(child, "description") == "Kids"
    assert list(field(child, "tags")) == ["pii"]
    pid_col = _column(child, "pid")
    assert field(pid_col, "nullable") is False
    assert field(pid_col, "description") == "Parent"

    # fk_a: null lists and absent optional defaulted
    edge_a = _edge_by_id(graph, "entity.p.child|fk_a")
    assert list(field(edge_a, "columns")) == []
    assert list(field(edge_a, "referenced_columns")) == []
    assert field(edge_a, "optional") is False

    # fk_b: given values kept
    edge_b = _edge_by_id(graph, "entity.p.child|fk_b")
    assert list(field(edge_b, "columns")) == ["pid"]
    assert list(field(edge_b, "referenced_columns")) == ["id"]
    assert field(edge_b, "optional") is True