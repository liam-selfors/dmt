# hotdocs-criterion: sha256:4a50fec2ba3e19ce4035fe6a9729a6dfb84afb2a78fd20fb478dc30854e83a93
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


def test_ac_man_008(tmp_path):
    m1 = make_manifest()
    m2 = copy.deepcopy(m1)
    m2.api = copy.deepcopy(API)

    assert field(m1, "api") is None

    d1 = manifest_types.manifest_to_dict(m1)
    d2 = manifest_types.manifest_to_dict(m2)

    # First: no "api" key.
    assert "api" not in d1

    # Second: "api" equals the mapping and is the last key.
    assert "api" in d2
    assert d2["api"] == API
    assert list(d2.keys())[-1] == "api"

    # Write and read back.
    p1 = str(tmp_path / "m1.json")
    p2 = str(tmp_path / "m2.json")
    manifest_types.write_manifest(m1, p1)
    manifest_types.write_manifest(m2, p2)
    r1 = manifest_types.read_manifest(p1)
    r2 = manifest_types.read_manifest(p2)

    assert field(r1, "api") is None
    assert field(r2, "api") == API
    assert r2 == m2

    # The api never affects node checksums.
    n1 = field(m1, "nodes")[UID]
    n2 = field(m2, "nodes")[UID]
    c1 = manifest_types.node_checksum(n1)
    c2 = manifest_types.node_checksum(n2)
    assert c1 == c2

    rn1 = field(r1, "nodes")[UID]
    rn2 = field(r2, "nodes")[UID]
    assert manifest_types.node_checksum(rn1) == c1
    assert manifest_types.node_checksum(rn2) == c2