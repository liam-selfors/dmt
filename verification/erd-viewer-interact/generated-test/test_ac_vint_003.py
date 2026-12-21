# hotdocs-criterion: sha256:86de144f43644d84e22727d9f29ce8dd5a8e311b3a9a05252339e00162954d44
"""AC-VINT-003: applyFilters and filtersFrom return exactly what QueryApi states."""

import erd_viewer_interact  # noqa: F401


ASSET = "static/explorer.js"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node(node_id, schema, tags, change, subject_area):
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


def _graph():
    return {
        "nodes": [
            _node("a", "core", ["x"], None, None),
            _node("b", "sales", ["y"], "added", None),
            _node("c", "core", ["y"], None, "s"),
        ],
        "edges": [],
        "subject_areas": ["s"],
        "schemas": ["core", "sales"],
        "packages": ["shop"],
    }


def test_apply_filters_results(asset_runner):
    run = asset_runner(ASSET)
    graph = _graph()

    assert run("applyFilters", [graph, {"schemas": ["core"]}]) == ["a", "c"]
    assert run("applyFilters", [graph, {"schemas": ["core"], "tags": ["y"]}]) == ["c"]
    assert run("applyFilters", [graph, {"changedOnly": True}]) == ["b"]
    assert run("applyFilters", [graph, {"subjectAreas": ["s"]}]) == ["c"]
    assert run("applyFilters", [graph, {}]) == ["a", "b", "c"]


def _assert_filters(result, expected):
    for key, value in expected.items():
        assert field(result, key) == value, key
    if isinstance(result, dict):
        assert set(result.keys()) == set(expected.keys())


def test_filters_from_pairs(asset_runner):
    run = asset_runner(ASSET)

    pairs = [
        ["schemas", "core"],
        ["changedOnly", "1"],
        ["bogus", "x"],
        ["tags", "y"],
        ["schemas", "erp"],
    ]
    result = run("filtersFrom", [pairs])
    _assert_filters(
        result,
        {
            "schemas": ["core", "erp"],
            "tags": ["y"],
            "subjectAreas": [],
            "packages": [],
            "changedOnly": True,
        },
    )


def test_filters_from_empty(asset_runner):
    run = asset_runner(ASSET)

    result = run("filtersFrom", [[]])
    _assert_filters(
        result,
        {
            "schemas": [],
            "tags": [],
            "subjectAreas": [],
            "packages": [],
            "changedOnly": False,
        },
    )