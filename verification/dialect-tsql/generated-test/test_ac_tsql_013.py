# hotdocs-criterion: sha256:561a7ae3c504ee7a1f28c4533a779fbfb49b3d7c5124902aa986f70a6473ef0d
"""AC-TSQL-013: per-variant capabilities of the T-SQL dialect (covers R-TSQL-001)."""

import pytest

import dialect_tsql


KINDS = ["primary_key", "unique", "foreign_key", "check"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def caps_of(variant):
    d = dialect_tsql.dialect(variant)
    return field(d, "capabilities")


def per_kind(caps, name, kind):
    return field(caps, name)[kind]


def modes_of(caps, kind):
    return list(per_kind(caps, "modes", kind))


def assert_base_fields(caps):
    assert field(caps, "grants") is True
    assert field(caps, "rename_table") is True
    assert field(caps, "constraint_names") is True
    assert field(caps, "drop_constraint") is True
    assert field(caps, "index_blocks_alter") is False
    assert field(caps, "max_identifier_length") == 128


@pytest.mark.parametrize("variant", ["sqlserver", "synapse", "fabric"])
def test_dialect_identity(variant):
    d = dialect_tsql.dialect(variant)
    assert field(d, "name") == "tsql"
    assert field(d, "variant") == variant


def test_sqlserver_capabilities():
    caps = caps_of("sqlserver")
    for kind in KINDS:
        assert modes_of(caps, kind) == ["native"], kind
        assert per_kind(caps, "defaults", kind) == "native", kind
        assert per_kind(caps, "inline", kind) is True, kind
        assert per_kind(caps, "alter_add", kind) is True, kind
    for name in ["fk_actions", "transactional_ddl", "indexes", "identity",
                 "comments", "alter_type", "rename_column"]:
        assert field(caps, name) is True, name
    assert_base_fields(caps)


def test_synapse_capabilities():
    caps = caps_of("synapse")
    assert modes_of(caps, "primary_key") == ["informational"]
    assert modes_of(caps, "unique") == ["informational"]
    assert modes_of(caps, "foreign_key") == []
    assert modes_of(caps, "check") == []
    assert per_kind(caps, "defaults", "primary_key") == "informational"
    assert per_kind(caps, "defaults", "unique") == "informational"
    assert per_kind(caps, "defaults", "foreign_key") == "test"
    assert per_kind(caps, "defaults", "check") == "test"
    for name in ["inline", "alter_add"]:
        assert per_kind(caps, name, "primary_key") is True, name
        assert per_kind(caps, name, "unique") is True, name
        assert per_kind(caps, name, "foreign_key") is False, name
        assert per_kind(caps, name, "check") is False, name
    assert field(caps, "fk_actions") is False
    assert field(caps, "transactional_ddl") is False
    assert field(caps, "indexes") is True
    assert field(caps, "identity") is True
    assert field(caps, "comments") is False
    assert field(caps, "alter_type") is True
    assert field(caps, "rename_column") is True
    assert_base_fields(caps)


def test_fabric_capabilities():
    caps = caps_of("fabric")
    for kind in ["primary_key", "unique", "foreign_key"]:
        assert modes_of(caps, kind) == ["informational"], kind
        assert per_kind(caps, "defaults", kind) == "informational", kind
        assert per_kind(caps, "alter_add", kind) is True, kind
    assert modes_of(caps, "check") == []
    assert per_kind(caps, "defaults", "check") == "test"
    assert per_kind(caps, "alter_add", "check") is False
    for kind in KINDS:
        assert per_kind(caps, "inline", kind) is False, kind
    for name in ["fk_actions", "transactional_ddl", "indexes", "identity",
                 "comments", "alter_type", "rename_column"]:
        assert field(caps, name) is False, name
    assert_base_fields(caps)