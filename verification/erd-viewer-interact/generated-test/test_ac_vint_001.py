# hotdocs-criterion: sha256:6cc7e18481f14be2f490722c56cebecffb7ee7cc2b647427df30db65a69565ef
import erd_viewer_interact


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def column(name):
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


def node(name, columns=(), description=""):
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
        "columns": [column(c) for c in columns],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_graph():
    return {
        "nodes": [
            node("customer", ["id", "email"], "people"),
            node("customer_profile"),
            node("orders", ["customer_id"]),
            node("region"),
        ],
        "edges": [],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def normalize(results):
    return [
        {
            "id": field(r, "id"),
            "score": field(r, "score"),
            "match": field(r, "match"),
            "column": field(r, "column"),
        }
        for r in results
    ]


def test_ac_vint_001_search(asset_runner):
    run = asset_runner("static/explorer.js")
    graph = make_graph()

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
    assert normalize(first) == expected_first
    assert len(first) == 3

    assert isinstance(second, list)
    assert normalize(second) == expected_first[:2]
    assert len(second) == 2

    assert isinstance(third, list)
    assert normalize(third) == [
        {"id": "customer", "score": 40, "match": "column", "column": "email"},
    ]

    assert isinstance(fourth, list)
    assert normalize(fourth) == [
        {"id": "customer", "score": 20, "match": "description", "column": None},
    ]

    assert fifth == []