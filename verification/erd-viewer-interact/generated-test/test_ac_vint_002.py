# hotdocs-criterion: sha256:5f0320286ccdf66509fc1e10fa9c6c3d1d1a4f47da9a7d39501d8241a71d3e27
import erd_viewer_interact


def make_node(node_id, schema):
    return {
        "id": node_id,
        "name": node_id,
        "schema": schema,
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": schema + "." + node_id,
        "subject_area": None,
        "tags": [],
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
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(name, source, target):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": [target + "_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def make_graph():
    nodes = [
        make_node("customer", "core"),
        make_node("line", "core"),
        make_node("orders", "core"),
        make_node("region", "core"),
        make_node("z", "sales"),
    ]
    edges = [
        make_edge("fk_c_r", "customer", "region"),
        make_edge("fk_l_o", "line", "orders"),
        make_edge("fk_o_c", "orders", "customer"),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core", "sales"],
        "packages": ["shop"],
    }


def test_ac_vint_002_neighborhood_and_shortest_path(asset_runner):
    assert erd_viewer_interact is not None
    run = asset_runner("static/explorer.js")
    graph = make_graph()

    assert run("neighborhood", [graph, ["orders"], 1]) == ["customer", "line", "orders"]
    assert run("neighborhood", [graph, ["orders"], 0]) == ["orders"]
    assert run("shortestPath", [graph, "line", "region"]) == [
        "line",
        "orders",
        "customer",
        "region",
    ]
    assert run("shortestPath", [graph, "line", "z"]) == []
    assert run("shortestPath", [graph, "z", "z"]) == ["z"]