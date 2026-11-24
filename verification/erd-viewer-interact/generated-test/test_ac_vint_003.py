# hotdocs-criterion: sha256:36536b134426109fa1d9fa263aeadbd917987e7c2e23734dab283646ac14fe1c
import erd_viewer_interact


def make_node(node_id, schema, tags, change, subject_area):
    return {
        "id": node_id,
        "name": node_id,
        "schema": schema,
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": schema + "." + node_id,
        "subject_area": subject_area,
        "tags": list(tags),
        "owner": None,
        "description": "",
        "columns": [
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "pk": True,
                "fk": False,
                "unique": False,
                "description": "",
                "classification": None,
            }
        ],
        "change": change,
        "dbt": {"sources": [], "models": []},
    }


def make_graph():
    nodes = [
        make_node("a", "core", ["x"], None, None),
        make_node("b", "sales", ["y"], "added", None),
        make_node("c", "core", ["y"], None, "s"),
    ]
    return {
        "nodes": nodes,
        "edges": [],
        "subject_areas": ["s"],
        "schemas": ["core", "sales"],
        "packages": ["shop"],
    }


def test_ac_vint_003_apply_filters(asset_runner):
    assert erd_viewer_interact is not None
    run = asset_runner("static/explorer.js")
    graph = make_graph()

    assert run("applyFilters", [graph, {"schemas": ["core"]}]) == ["a", "c"]
    assert run("applyFilters", [graph, {"schemas": ["core"], "tags": ["y"]}]) == ["c"]
    assert run("applyFilters", [graph, {"changedOnly": True}]) == ["b"]
    assert run("applyFilters", [graph, {"subjectAreas": ["s"]}]) == ["c"]
    assert run("applyFilters", [graph, {}]) == ["a", "b", "c"]


def test_ac_vint_003_filters_from(asset_runner):
    run = asset_runner("static/explorer.js")

    pairs = [
        ["schemas", "core"],
        ["changedOnly", "1"],
        ["bogus", "x"],
        ["tags", "y"],
        ["schemas", "erp"],
    ]
    assert run("filtersFrom", [pairs]) == {
        "schemas": ["core", "erp"],
        "tags": ["y"],
        "subjectAreas": [],
        "packages": [],
        "changedOnly": True,
    }
    assert run("filtersFrom", [[]]) == {
        "schemas": [],
        "tags": [],
        "subjectAreas": [],
        "packages": [],
        "changedOnly": False,
    }