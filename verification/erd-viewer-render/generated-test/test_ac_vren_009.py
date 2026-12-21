# hotdocs-criterion: sha256:3df3ef8d609a1ecb6b5a4c172e63ea940bbee94699653b74d0fddf54ec9db7bd
"""AC-VREN-009: pointerOffset computes the pointer position relative to a host rect.

Covers R-VREN-001.

Note on the criterion's second clause: it says the asset exports "exactly
the fifteen functions" of interface/assets/viewer.js.md, but that interface
lists sixteen exports (including `init`). The `asset_runner` fixture only
calls exports by name, and `init(document)` is never called by tests, so
the export set cannot be enumerated here. This test confirms that
`pointerOffset` is among the exports by calling it. It also calls a few
other documented exports whose results the spec determines exactly. The
fifteen-versus-sixteen discrepancy is a spec gap and is not guessed at.
"""

import erd_viewer_render  # noqa: F401  (component under test)

ASSET = "static/viewer.js"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_pointer_offset_integer_rect(asset_runner):
    run = asset_runner(ASSET)
    result = run(
        "pointerOffset",
        [130, 90, {"left": 100, "top": 50, "width": 400, "height": 300}],
    )
    assert field(result, "x") == 30
    assert field(result, "y") == 40
    assert result == {"x": 30, "y": 40}


def test_pointer_offset_fractional_rect(asset_runner):
    run = asset_runner(ASSET)
    result = run(
        "pointerOffset",
        [100.5, 50, {"left": 100, "top": 50.25, "width": 1, "height": 1}],
    )
    assert field(result, "x") == 0.5
    assert field(result, "y") == -0.25
    assert result == {"x": 0.5, "y": -0.25}


def test_pointer_offset_does_not_depend_on_width_height(asset_runner):
    run = asset_runner(ASSET)
    a = run("pointerOffset", [130, 90, {"left": 100, "top": 50, "width": 400, "height": 300}])
    b = run("pointerOffset", [130, 90, {"left": 100, "top": 50, "width": 1, "height": 1}])
    assert a == b == {"x": 30, "y": 40}


def test_documented_exports_are_callable(asset_runner):
    run = asset_runner(ASSET)

    # pointerOffset is among the exports (exercised above); a few other
    # documented exports with exactly specified results:
    assert run("escapeXml", ["a&b<c>\"d'"]) == "a&amp;b&lt;c&gt;&quot;d&#39;"
    assert run("changeClass", ["added"]) == "chg-added"
    assert run("changeClass", ["changed"]) == "chg-changed"
    assert run("changeClass", ["dropped"]) == "chg-dropped"
    assert run("changeClass", [None]) == ""
    assert run("areaColor", [None]) == "#ffffff"

    t = run("fitTransform", [{"w": 100, "h": 100}, {"w": 280, "h": 280}, 40])
    assert field(t, "scale") == 2
    assert field(t, "tx") == 40
    assert field(t, "ty") == 40