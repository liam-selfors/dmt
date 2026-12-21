# hotdocs-criterion: sha256:79b74d3f03844687710713f7decc33c900eb0a379d2fa6ded573c8d28325c584
import erd_viewer_interact  # noqa: F401


def _node(node_id, schema):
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


def _edge(name, source, target):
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


def _graph():
    nodes = [
        _node("line", "core"),
        _node("orders", "core"),
        _node("customer", "core"),
        _node("region", "core"),
        _node("z", "sales"),
    ]
    nodes.sort(key=lambda n: n["id"])
    edges = [
        _edge("fk_l_o", "line", "orders"),
        _edge("fk_o_c", "orders", "customer"),
        _edge("fk_c_r", "customer", "region"),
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
    run = asset_runner("static/explorer.js")
    g = _graph()

    assert run("neighborhood", [g, ["orders"], 1]) == ["customer", "line", "orders"]
    assert run("neighborhood", [g, ["orders"], 0]) == ["orders"]
    assert run("shortestPath", [g, "line", "region"]) == [
        "line",
        "orders",
        "customer",
        "region",
    ]
    assert run("shortestPath", [g, "line", "z"]) == []
    assert run("shortestPath", [g, "z", "z"]) == ["z"]