# hotdocs-criterion: sha256:d62249a4c679f7ec3547c73081e9abc63f403b16ea68ebba18b7074dd12be3d8
"""AC-MAN-010: Index.postgres and Manifest.platform round-trip, are omitted
when None, and leave the checksum of a node without them unchanged."""

import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UID = "entity.shop.orders"

IX_B_POSTGRES = {"method": "gin", "opclass": ["gin_trgm_ops"]}
PLATFORM = {"postgres": {"extensions": [{"name": "pg_trgm", "schema": None}]}}


def make_ix_a():
    # Built without passing the postgres field at all.
    return manifest_types.Index(name="ix_a", columns=["name"], unique=False)


def make_ix_b():
    return manifest_types.Index(
        name="ix_b",
        columns=["name"],
        unique=False,
        postgres={"method": "gin", "opclass": ["gin_trgm_ops"]},
    )


def make_column():
    return manifest_types.Column(name="name", type="string")


def make_node(indexes):
    return manifest_types.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[make_column()],
        indexes=indexes,
        original_file_path="models/orders.yml",
    )


def make_manifest(node, platform):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
        platform=platform,
    )


def index_by_name(indexes, name):
    for ix in indexes:
        if field(ix, "name") == name:
            return ix
    raise AssertionError("index " + repr(name) + " not found")


def test_ac_man_010_round_trip_and_omission():
    node = make_node([make_ix_a(), make_ix_b()])
    m = make_manifest(node, {"postgres": {"extensions": [{"name": "pg_trgm", "schema": None}]}})

    d = manifest_types.manifest_to_dict(m)
    d = json.loads(json.dumps(d))

    # Serialized form: ix_a has no "postgres" key; ix_b has it.
    d_indexes = d["nodes"][UID]["indexes"]
    d_ix_a = index_by_name(d_indexes, "ix_a")
    d_ix_b = index_by_name(d_indexes, "ix_b")
    assert "postgres" not in d_ix_a
    assert d_ix_b["postgres"] == IX_B_POSTGRES
    assert d["platform"] == PLATFORM

    m2 = manifest_types.manifest_from_dict(d)

    nodes2 = field(m2, "nodes")
    node2 = nodes2[UID]
    indexes2 = field(node2, "indexes")
    ix_a2 = index_by_name(indexes2, "ix_a")
    ix_b2 = index_by_name(indexes2, "ix_b")

    assert field(ix_b2, "postgres") == IX_B_POSTGRES
    assert field(ix_a2, "postgres") is None
    assert field(m2, "platform") == PLATFORM

    # Re-serializing the round-tripped manifest keeps ix_a without "postgres".
    d2 = manifest_types.manifest_to_dict(m2)
    assert "postgres" not in index_by_name(d2["nodes"][UID]["indexes"], "ix_a")


def test_ac_man_010_platform_none_has_no_key():
    node = make_node([make_ix_a()])
    m = make_manifest(node, None)

    d = manifest_types.manifest_to_dict(m)
    assert "platform" not in d

    m2 = manifest_types.manifest_from_dict(json.loads(json.dumps(d)))
    assert field(m2, "platform") is None

    # A manifest built without passing platform at all also has no key.
    m_default = manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: make_node([make_ix_a()])},
    )
    assert field(m_default, "platform") is None
    assert "platform" not in manifest_types.manifest_to_dict(m_default)


def test_ac_man_010_checksum_unchanged_without_postgres():
    # Node whose only index is ix_a, built without the postgres field.
    node_without_field = make_node([make_ix_a()])
    checksum_without_field = manifest_types.node_checksum(node_without_field)

    # Same node, with postgres explicitly None.
    node_explicit_none = make_node(
        [manifest_types.Index(name="ix_a", columns=["name"], unique=False, postgres=None)]
    )
    assert manifest_types.node_checksum(node_explicit_none) == checksum_without_field

    # Same node, read from a dict whose index has no "postgres" key at all
    # (the shape that existed before this field).
    m = make_manifest(make_node([make_ix_a()]), None)
    d = json.loads(json.dumps(manifest_types.manifest_to_dict(m)))
    for ix in d["nodes"][UID]["indexes"]:
        ix.pop("postgres", None)
    d.pop("platform", None)
    m_old = manifest_types.manifest_from_dict(d)
    node_old = field(m_old, "nodes")[UID]
    assert manifest_types.node_checksum(node_old) == checksum_without_field

    # Round-tripping the node keeps its checksum.
    m_rt = manifest_types.manifest_from_dict(
        json.loads(json.dumps(manifest_types.manifest_to_dict(m)))
    )
    assert manifest_types.node_checksum(field(m_rt, "nodes")[UID]) == checksum_without_field