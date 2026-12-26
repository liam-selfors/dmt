# hotdocs-criterion: sha256:2a484a51bfc2dcbf92e49602b0ae63267a8b77439d829a0058f319c4c0021152
import copy

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


API = {"title": "Größe", "endpoints": [{"name": "a", "status": 200}]}


def _node():
    return manifest_types.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        original_file_path="models/orders.yml",
    )


def _manifest(api):
    kwargs = dict(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": _node()},
    )
    if api is not None:
        kwargs["api"] = api
    return manifest_types.Manifest(**kwargs)


def test_ac_man_008_api_kept_as_given(tmp_path):
    first = _manifest(None)
    second = _manifest(copy.deepcopy(API))
    # keep metadata identical so the only difference is api
    second.metadata = copy.deepcopy(first.metadata)

    d1 = manifest_types.manifest_to_dict(first)
    d2 = manifest_types.manifest_to_dict(second)

    # First: no api key, read back as None
    assert "api" not in d1
    p1 = tmp_path / "first.json"
    manifest_types.write_manifest(first, str(p1))
    back1 = manifest_types.read_manifest(str(p1))
    assert field(back1, "api") is None

    # Second: api equals the mapping, is the last key, round-trips equal
    assert "api" in d2
    assert d2["api"] == API
    assert list(d2.keys())[-1] == "api"
    p2 = tmp_path / "second.json"
    manifest_types.write_manifest(second, str(p2))
    back2 = manifest_types.read_manifest(str(p2))
    assert back2 == second
    assert field(back2, "api") == API

    # api does not affect node checksums
    n1 = field(first, "nodes")["entity.shop.orders"]
    n2 = field(second, "nodes")["entity.shop.orders"]
    c1 = manifest_types.node_checksum(n1)
    c2 = manifest_types.node_checksum(n2)
    assert c1 == c2

    rb1 = field(back1, "nodes")["entity.shop.orders"]
    rb2 = field(back2, "nodes")["entity.shop.orders"]
    assert manifest_types.node_checksum(rb1) == manifest_types.node_checksum(rb2) == c1