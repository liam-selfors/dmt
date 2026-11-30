# hotdocs-criterion: sha256:435c2cdbc19a8fbac05358f4d58f692fd2850f40c0b2702e045a89ee091ef8be
"""AC-VREN-009: pointerOffset, and the asset's export set (R-VREN-001)."""

import pytest

import erd_viewer_render  # noqa: F401  (module under test; locates the asset)


ASSET = "static/viewer.js"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node(node_id, name):
    return {
        "id": node_id,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": "sales",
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


def _edge():
    return {
        "id": "entity.shop.orders|fk_orders_customer",
        "source": "entity.shop.orders",
        "target": "entity.shop.customer",
        "name": "fk_orders_customer",
        "columns": ["customer_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _layout(column_mode):
    return {
        "direction": "LR",
        "column_mode": column_mode,
        "positions": {
            "entity.shop.customer": {"x": 0, "y": 0, "w": 240, "h": 54, "layer": 0},
            "entity.shop.orders": {"x": 360, "y": 0, "w": 240, "h": 54, "layer": 1},
        },
        "routes": {
            "entity.shop.orders|fk_orders_customer": [
                [360, 27], [300, 27], [300, 27], [240, 27]
            ]
        },
        "width": 600,
        "height": 54,
    }


def _data():
    graph = {
        "nodes": [
            _node("entity.shop.customer", "customer"),
            _node("entity.shop.orders", "orders"),
        ],
        "edges": [_edge()],
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }
    return {
        "graph": graph,
        "layouts": {
            "keys": _layout("keys"),
            "all": _layout("all"),
            "none": _layout("none"),
        },
    }


def test_pointer_offset_values(asset_runner):
    run = asset_runner(ASSET)
    first = run(
        "pointerOffset",
        [130, 90, {"left": 100, "top": 50, "width": 400, "height": 300}],
    )
    second = run(
        "pointerOffset",
        [100.5, 50, {"left": 100, "top": 50.25, "width": 1, "height": 1}],
    )
    assert first == {"x": 30, "y": 40}
    assert second == {"x": 0.5, "y": -0.25}


def test_asset_exports_the_interface_functions(asset_runner):
    run = asset_runner(ASSET)
    data = _data()
    viewport = {"w": 800, "h": 600}
    layout = data["layouts"]["keys"]
    transform = {"scale": 1, "tx": 0, "ty": 0}

    # Each export the interface names (except init, which takes a DOM
    # object and is never called by tests) is present and callable with
    # valid arguments.
    assert run("escapeXml", ["a<b"]) == "a&lt;b"
    assert run("changeClass", ["added"]) == "chg-added"
    assert run("areaColor", [None]) == "#ffffff"
    assert isinstance(run("crowFoot", [0, 0, "right", "one", False]), str)
    assert isinstance(run("fitTransform", [{"w": 100, "h": 100}, viewport, 40]), dict)
    assert run("visibleIds", [layout, transform, viewport, 100]) == [
        "entity.shop.customer",
        "entity.shop.orders",
    ]
    rect = run("minimapRect", [layout, transform, viewport])
    assert isinstance(rect, dict)
    for key in ("k", "ox", "oy", "x", "y", "w", "h"):
        field(rect, key)
    assert isinstance(
        run(
            "nodeSvg",
            [data["graph"]["nodes"][0], layout["positions"]["entity.shop.customer"], "keys", ""],
        ),
        str,
    )
    assert isinstance(
        run("edgeSvg", [_edge(), layout["routes"]["entity.shop.orders|fk_orders_customer"]]),
        str,
    )
    state = run("initialState", [data, viewport])
    assert isinstance(state, dict)
    assert field(state, "mode") == "keys"
    new_state = run("reduce", [state, {"type": "fit"}, data])
    assert isinstance(new_state, dict)
    assert isinstance(run("sceneSvg", [data, state]), str)
    assert isinstance(run("minimapSvg", [data, state]), str)
    assert isinstance(run("exportSvg", [data, state]), str)
    assert run(
        "pointerOffset",
        [130, 90, {"left": 100, "top": 50, "width": 400, "height": 300}],
    ) == {"x": 30, "y": 40}


def test_asset_has_no_unlisted_export(asset_runner):
    run = asset_runner(ASSET)
    with pytest.raises(Exception):
        run("notAnInterfaceExport", [])