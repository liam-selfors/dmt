# hotdocs-criterion: sha256:2fdb37793bd782b3147295c896dddd62b1b5caabb2bb015953a536aeb1bc1cc5
import pytest

import erd_viewer_interact


@pytest.fixture
def run(asset_runner):
    return asset_runner("static/explorer.js")


def test_parse_hash_full(run):
    result = run("parseHash", ["#focus=entity.shop.orders&hops=2&q=a%20b&path=x,y"])
    assert result == {
        "focus": "entity.shop.orders",
        "hops": 2,
        "q": "a b",
        "path": ["x", "y"],
    }


def test_parse_hash_empty(run):
    assert run("parseHash", [""]) == {}


def test_format_hash_orders_keys_and_encodes(run):
    assert run("formatHash", [{"q": "a b", "focus": "f"}]) == "#focus=f&q=a%20b"


def test_format_hash_omits_empty_and_encodes_path_ids(run):
    state = {"focus": "f", "hops": 2, "q": "", "path": ["a b", "c"]}
    assert run("formatHash", [state]) == "#focus=f&hops=2&path=a%20b,c"


def test_format_hash_nothing_to_write(run):
    assert run("formatHash", [{}]) == ""