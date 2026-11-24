# hotdocs-criterion: sha256:1b3f395a22905f1292ca06de6dc28e3852eb41105bdb18534ed820cffe37a050
import erd_viewer_interact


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