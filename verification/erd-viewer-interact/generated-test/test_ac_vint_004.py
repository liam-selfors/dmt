# hotdocs-criterion: sha256:dcea3e8fd89a30eb754d11bf801fe674e41c58630176cd23d8c8b6f1e81eebf8
import erd_viewer_interact  # noqa: F401


def test_ac_vint_004_parse_and_format_hash(asset_runner):
    run = asset_runner("static/explorer.js")

    parsed = run("parseHash", ["#focus=entity.shop.orders&hops=2&q=a%20b&path=x,y"])
    assert parsed == {
        "focus": "entity.shop.orders",
        "hops": 2,
        "q": "a b",
        "path": ["x", "y"],
    }

    assert run("parseHash", [""]) == {}

    assert run("formatHash", [{"q": "a b", "focus": "f"}]) == "#focus=f&q=a%20b"

    assert (
        run("formatHash", [{"focus": "f", "hops": 2, "q": "", "path": ["a b", "c"]}])
        == "#focus=f&hops=2&path=a%20b,c"
    )

    assert run("formatHash", [{}]) == ""