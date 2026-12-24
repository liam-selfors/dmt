# hotdocs-criterion: sha256:92f844b84481367a3f188f2f0efffe9c9e408ccfafd7529b14a35eb452b6381e
import copy

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


API = {"title": "Größe", "endpoints": [{"name": "a", "status": 200}]}
UID = "entity.shop.orders"


def make_node():
    return manifest_types.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        original_file_path="models/orders.yml",
    )


def make_manifest(**extra):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: make_node()},
        **extra
    )


def test_ac_man_008_api_kept_as_given(tmp_path):
    first = make_manifest()
    second = make_manifest(api=copy.deepcopy(API))
    second.metadata = copy.deepcopy(first.metadata)

    d1 = manifest_types.manifest_to_dict(first)
    d2 = manifest_types.manifest_to_dict(second)

    # First: no api key, reads back as None.
    assert "api" not in d1
    p1 = str(tmp_path / "first.json")
    manifest_types.write_manifest(first, p1)
    back1 = manifest_types.read_manifest(p1)
    assert field(back1, "api") is None

    # Second: api equals the mapping and is the last key; round-trips.
    assert d2["api"] == API
    assert list(d2.keys())[-1] == "api"
    p2 = str(tmp_path / "second.json")
    manifest_types.write_manifest(second, p2)
    back2 = manifest_types.read_manifest(p2)
    assert back2 == second
    assert field(back2, "api") == API

    # api does not affect node checksums.
    n1 = field(first, "nodes")[UID]
    n2 = field(second, "nodes")[UID]
    assert manifest_types.node_checksum(n1) == manifest_types.node_checksum(n2)
    bn1 = field(back1, "nodes")[UID]
    bn2 = field(back2, "nodes")[UID]
    assert manifest_types.node_checksum(bn1) == manifest_types.node_checksum(bn2)