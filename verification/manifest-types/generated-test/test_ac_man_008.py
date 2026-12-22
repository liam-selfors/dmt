# hotdocs-criterion: sha256:57ea581c6c6c5f255791ceda68997711bcbb0f4e475d65c8578d06e34eeef5dc
import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


API = {"title": "Größe", "endpoints": [{"name": "a", "status": 200}]}


def make_node():
    return manifest_types.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            manifest_types.Column(
                name="customer_id",
                type="bigint",
                nullable=False,
            )
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


def make_manifest(metadata, api_given, api=None):
    kwargs = dict(
        metadata=dict(metadata),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": make_node()},
    )
    if api_given:
        kwargs["api"] = api
    return manifest_types.Manifest(**kwargs)


def test_ac_man_008_api_kept_as_given(tmp_path):
    metadata = manifest_types.new_metadata()
    m1 = make_manifest(metadata, api_given=False)
    m2 = make_manifest(
        metadata,
        api_given=True,
        api={"title": "Größe", "endpoints": [{"name": "a", "status": 200}]},
    )

    d1 = manifest_types.manifest_to_dict(m1)
    d2 = manifest_types.manifest_to_dict(m2)

    # First: no api key in the dict
    assert "api" not in d1

    # Second: api key holds an equal value and is the last key
    assert "api" in d2
    assert d2["api"] == API
    assert list(d2.keys())[-1] == "api"

    # Write and read back
    p1 = str(tmp_path / "m1" / "manifest.json")
    p2 = str(tmp_path / "m2" / "manifest.json")
    (tmp_path / "m1").mkdir()
    (tmp_path / "m2").mkdir()
    manifest_types.write_manifest(m1, p1)
    manifest_types.write_manifest(m2, p2)
    r1 = manifest_types.read_manifest(p1)
    r2 = manifest_types.read_manifest(p2)

    assert field(r1, "api") is None
    assert r2 == m2
    assert field(r2, "api") == API

    # The two nodes have equal checksums
    n1 = field(m1, "nodes")["entity.shop.orders"]
    n2 = field(m2, "nodes")["entity.shop.orders"]
    assert manifest_types.node_checksum(n1) == manifest_types.node_checksum(n2)

    rn1 = field(r1, "nodes")["entity.shop.orders"]
    rn2 = field(r2, "nodes")["entity.shop.orders"]
    assert manifest_types.node_checksum(rn1) == manifest_types.node_checksum(rn2)
    assert manifest_types.node_checksum(rn1) == manifest_types.node_checksum(n1)