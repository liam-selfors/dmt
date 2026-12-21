# hotdocs-criterion: sha256:da3cdbeb101910e828112eab29627f3c21fc73941d1e8cb5590e26297195a6a5
import erd_layout


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(name):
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
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False,
             "pk": True, "fk": False, "unique": False,
             "description": "", "classification": None},
            {"name": "ref_id", "type": "bigint", "nullable": True,
             "pk": False, "fk": True, "unique": False,
             "description": "", "classification": None},
            {"name": "other_ref_id", "type": "bigint", "nullable": True,
             "pk": False, "fk": True, "unique": False,
             "description": "", "classification": None},
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_edge(source, target, column):
    src = "entity.shop." + source
    name = "fk_" + source + "_" + target
    return {
        "id": src + "|" + name,
        "source": src,
        "target": "entity.shop." + target,
        "name": name,
        "columns": [column],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": True,
        "mode": None,
        "change": None,
    }


def build_graph():
    names = ["a", "b", "c", "d", "x", "y"]
    nodes = sorted((make_node(n) for n in names), key=lambda n: n["id"])
    edges = [
        make_edge("a", "b", "ref_id"),
        make_edge("b", "c", "ref_id"),
        make_edge("d", "c", "ref_id"),
        make_edge("x", "y", "ref_id"),
        make_edge("y", "x", "ref_id"),
        make_edge("x", "c", "other_ref_id"),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def _layers(result):
    positions = field(result, "positions")
    out = {}
    for name in ["a", "b", "c", "d", "x", "y"]:
        uid = "entity.shop." + name
        assert uid in positions, uid
        out[name] = field(positions[uid], "layer")
    return out


def test_ac_lay_002_layers_per_strongly_connected_component():
    result = erd_layout.layout(build_graph())
    layers = _layers(result)
    assert layers["c"] == 0
    assert layers["b"] == 1
    assert layers["d"] == 1
    assert layers["a"] == 2
    assert layers["x"] == 1
    assert layers["y"] == 1


def test_ac_lay_002_layers_same_for_tb_direction():
    result = erd_layout.layout(build_graph(), direction="TB")
    layers = _layers(result)
    assert layers == {"a": 2, "b": 1, "c": 0, "d": 1, "x": 1, "y": 1}