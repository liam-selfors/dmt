# hotdocs-criterion: sha256:18bdbc00832bd5a85e075674b7483b450ca4fd4529af7d4da1347570409a4c75
import erd_viewer_interact


def column(name, type_="text", pk=False, fk=False):
    return {
        "name": name,
        "type": type_,
        "nullable": not pk,
        "pk": pk,
        "fk": fk,
        "unique": False,
        "description": "",
        "classification": None,
    }


def node(name, columns=None, description=""):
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
        "columns": columns or [],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_graph():
    nodes = [
        node(
            "customer",
            [column("id", "bigint", pk=True), column("email", "text")],
            "people",
        ),
        node("customer_profile"),
        node("orders", [column("customer_id", "bigint", fk=True)]),
        node("region"),
    ]
    nodes.sort(key=lambda n: n["id"])
    return {
        "nodes": nodes,
        "edges": [],
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_ac_vint_001_search(asset_runner):
    assert erd_viewer_interact is not None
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
    assert first == expected_first
    assert second == expected_first[:2]
    assert third == [
        {"id": "customer", "score": 40, "match": "column", "column": "email"}
    ]
    assert fourth == [
        {"id": "customer", "score": 20, "match": "description", "column": None}
    ]
    assert fifth == []