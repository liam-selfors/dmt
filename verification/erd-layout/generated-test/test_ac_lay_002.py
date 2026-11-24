# hotdocs-criterion: sha256:2fe265e7b655e4582288c7823b0036a7ef60ecfd1409fb2fa0118961caa4ab0d
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, pk=False, fk=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": not pk,
        "pk": pk,
        "fk": fk,
        "unique": False,
        "description": "",
        "classification": None,
    }


def _node(name, fk_columns):
    columns = [_column("id", pk=True)]
    for col in fk_columns:
        columns.append(_column(col, fk=True))
    return {
        "id": "entity.shop." + name,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _edge(source, target):
    name = "fk_" + source + "_" + target
    return {
        "id": "entity.shop." + source + "|" + name,
        "source": "entity.shop." + source,
        "target": "entity.shop." + target,
        "name": name,
        "columns": [target + "_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _build_graph():
    references = [
        ("a", "b"),
        ("b", "c"),
        ("d", "c"),
        ("x", "y"),
        ("y", "x"),
        ("x", "c"),
    ]
    fk_cols = {}
    for src, tgt in references:
        fk_cols.setdefault(src, []).append(tgt + "_id")
    names = ["a", "b", "c", "d", "x", "y"]
    nodes = [_node(n, fk_cols.get(n, [])) for n in names]
    nodes.sort(key=lambda n: n["id"])
    edges = [_edge(s, t) for s, t in references]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_ac_lay_002_layers_per_strongly_connected_component():
    graph = _build_graph()
    result = erd_layout.layout(graph)
    positions = field(result, "positions")

    def layer_of(name):
        key = "entity.shop." + name
        if isinstance(positions, dict):
            pos = positions[key]
        else:
            pos = getattr(positions, key)
        return field(pos, "layer")

    assert layer_of("c") == 0
    assert layer_of("b") == 1
    assert layer_of("d") == 1
    assert layer_of("a") == 2
    assert layer_of("x") == 1
    assert layer_of("y") == 1