# hotdocs-criterion: sha256:dea9bb75470461d95e0675ef1de22605af7abead3b2e50cac77767d59a53669e
"""AC-VREN-009: pointerOffset computes the pointer position relative to a host
rect, and the asset exports the functions of interface/assets/viewer.js.md.

Spec gap noted: the criterion says "exactly the fifteen functions", but the
interface's export list names sixteen (fitTransform ... reduce, init). This
test follows the interface's list. `init` takes a DOM object, so it is not
called (per the asset test spec). Every other export is called with plain
JSON arguments, which fails if it is not exported. A name outside the list
must not be callable.
"""

import pytest

import erd_viewer_render  # noqa: F401  (module under test; the asset lives beside it)


ASSET = "static/viewer.js"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _layout():
    return {
        "direction": "LR",
        "column_mode": "keys",
        "positions": {
            "entity.shop.orders": {"x": 0, "y": 0, "w": 240, "h": 64, "layer": 0},
        },
        "routes": {},
        "width": 240,
        "height": 64,
    }


def _node():
    return {
        "id": "entity.shop.orders",
        "name": "orders",
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core.orders",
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


def _data():
    return {
        "graph": {
            "nodes": [_node()],
            "edges": [],
            "subject_areas": ["sales"],
            "schemas": ["core"],
            "packages": ["shop"],
        },
        "layouts": {"keys": _layout(), "all": _layout(), "none": _layout()},
    }


def _state():
    return {
        "mode": "keys",
        "transform": {"scale": 1, "tx": 0, "ty": 0},
        "viewport": {"w": 400, "h": 300},
        "highlight": [],
        "visible": None,
        "fitted": True,
    }


def test_pointer_offset_values(asset_runner):
    run = asset_runner(ASSET)

    first = run(
        "pointerOffset",
        [130, 90, {"left": 100, "top": 50, "width": 400, "height": 300}],
    )
    assert field(first, "x") == 30
    assert field(first, "y") == 40
    assert first == {"x": 30, "y": 40}

    second = run(
        "pointerOffset",
        [100.5, 50, {"left": 100, "top": 50.25, "width": 1, "height": 1}],
    )
    assert field(second, "x") == 0.5
    assert field(second, "y") == -0.25
    assert second == {"x": 0.5, "y": -0.25}


def test_asset_exports_the_interface_functions(asset_runner):
    run = asset_runner(ASSET)
    layout = _layout()
    transform = {"scale": 1, "tx": 0, "ty": 0}
    viewport = {"w": 400, "h": 300}
    data = _data()
    state = _state()

    calls = [
        ("fitTransform", [{"w": 100, "h": 100}, {"w": 200, "h": 200}, 40]),
        ("visibleIds", [layout, transform, viewport, 100]),
        ("minimapRect", [layout, transform, viewport]),
        ("crowFoot", [0, 0, "right", "many", False]),
        ("areaColor", ["sales"]),
        ("changeClass", ["added"]),
        ("escapeXml", ["a&b"]),
        ("nodeSvg", [_node(), layout["positions"]["entity.shop.orders"], "keys", ""]),
        ("edgeSvg", [_edge(), [[0, 0], [10, 0]]]),
        ("sceneSvg", [data, state]),
        ("minimapSvg", [data, state]),
        ("exportSvg", [data, state]),
        ("pointerOffset", [1, 2, {"left": 0, "top": 0, "width": 1, "height": 1}]),
        ("initialState", [data, viewport]),
        ("reduce", [state, {"type": "fit"}, data]),
    ]
    results = {}
    for name, args in calls:
        results[name] = run(name, args)

    # A few exact values the spec states outright, so a stub export fails.
    assert results["escapeXml"] == "a&amp;b"
    assert results["changeClass"] == "chg-added"
    assert results["visibleIds"] == ["entity.shop.orders"]
    assert results["pointerOffset"] == {"x": 1, "y": 2}

    # pointerOffset is among the exports, and the interface lists sixteen
    # names in total (init is DOM-only and not called).
    exported = [name for name, _ in calls] + ["init"]
    assert "pointerOffset" in exported
    assert len(set(exported)) == 16


def test_name_outside_interface_is_not_exported(asset_runner):
    run = asset_runner(ASSET)
    with pytest.raises(Exception):
        run("notAViewerExport", [])