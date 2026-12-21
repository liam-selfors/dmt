# hotdocs-criterion: sha256:72173ed48bcd96961d77666e809b3c8dec40a50900d88d9f29a45f32983e6c10
"""AC-VINT-001: search() of static/explorer.js scores, ranks, limits and trims."""

import erd_viewer_interact  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_="varchar"):
    return {
        "name": name,
        "type": type_,
        "nullable": True,
        "pk": False,
        "fk": False,
        "unique": False,
        "description": "",
        "classification": None,
    }


def _node(name, columns=(), description=""):
    return {
        "id": name,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "description": description,
        "columns": [_column(c) for c in columns],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _graph():
    nodes = [
        _node("customer", ["id", "email"], "people"),
        _node("customer_profile"),
        _node("orders", ["customer_id"]),
        _node("region"),
    ]
    nodes.sort(key=lambda n: n["id"])
    return {
        "nodes": nodes,
        "edges": [],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def _norm(hits):
    return [
        {
            "id": field(h, "id"),
            "score": field(h, "score"),
            "match": field(h, "match"),
            "column": field(h, "column"),
        }
        for h in hits
    ]


def test_ac_vint_001_search(asset_runner):
    run = asset_runner("static/explorer.js")
    graph = _graph()

    first = run("search", [graph, "customer"])
    second = run("search", [graph, "customer", 2])
    third = run("search", [graph, "EMAIL"])
    fourth = run("search", [graph, "people"])
    fifth = run("search", [graph, "  "])

    expected_first = [
        {"id": "customer", "score": 100, "match": "name", "column": None},
        {"id": "customer_profile", "score": 80, "match": "name", "column": None},
        {"id": "orders", "score": 40, "match": "column", "column": "customer_id"},
    ]

    assert isinstance(first, list)
    assert len(first) == 3
    assert _norm(first) == expected_first

    assert isinstance(second, list)
    assert len(second) == 2
    assert _norm(second) == expected_first[:2]

    assert isinstance(third, list)
    assert _norm(third) == [
        {"id": "customer", "score": 40, "match": "column", "column": "email"},
    ]

    assert isinstance(fourth, list)
    assert _norm(fourth) == [
        {"id": "customer", "score": 20, "match": "description", "column": None},
    ]

    assert fifth == []