# hotdocs-criterion: sha256:6e1b461458f9400f4db3a66116dd318b80e731a8fda368fc169789d88418565c
"""AC-TSQL-013: capability matrices of the three T-SQL variants (R-TSQL-001)."""

import pytest

import dialect_tsql


KINDS = ("primary_key", "unique", "foreign_key", "check")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def per_kind(mapping, kind):
    return field(mapping, kind)


def caps_of(variant):
    d = dialect_tsql.dialect(variant)
    assert field(d, "name") == "tsql"
    assert field(d, "variant") == variant
    return field(d, "capabilities")


def assert_base_fields(caps):
    assert field(caps, "grants") is True
    assert field(caps, "rename_table") is True
    assert field(caps, "constraint_names") is True
    assert field(caps, "drop_constraint") is True
    assert field(caps, "index_blocks_alter") is False
    assert field(caps, "max_identifier_length") == 128


def assert_modes(caps, expected):
    modes = field(caps, "modes")
    for kind in KINDS:
        assert list(per_kind(modes, kind)) == expected[kind], kind


def assert_defaults(caps, expected):
    defaults = field(caps, "defaults")
    for kind in KINDS:
        assert per_kind(defaults, kind) == expected[kind], kind


def assert_flags(caps, name, expected):
    mapping = field(caps, name)
    for kind in KINDS:
        assert per_kind(mapping, kind) is expected[kind], (name, kind)


def assert_scalars(caps, expected):
    for name, value in expected.items():
        assert field(caps, name) is value, name


def test_sqlserver_capabilities():
    caps = caps_of("sqlserver")
    assert_modes(caps, {k: ["native"] for k in KINDS})
    assert_defaults(caps, {k: "native" for k in KINDS})
    assert_flags(caps, "inline", {k: True for k in KINDS})
    assert_flags(caps, "alter_add", {k: True for k in KINDS})
    assert_scalars(caps, {
        "fk_actions": True,
        "transactional_ddl": True,
        "indexes": True,
        "identity": True,
        "comments": True,
        "alter_type": True,
        "rename_column": True,
    })
    assert_base_fields(caps)


def test_synapse_capabilities():
    caps = caps_of("synapse")
    assert_modes(caps, {
        "primary_key": ["informational"],
        "unique": ["informational"],
        "foreign_key": [],
        "check": [],
    })
    assert_defaults(caps, {
        "primary_key": "informational",
        "unique": "informational",
        "foreign_key": "test",
        "check": "test",
    })
    pk_unique_only = {
        "primary_key": True,
        "unique": True,
        "foreign_key": False,
        "check": False,
    }
    assert_flags(caps, "inline", pk_unique_only)
    assert_flags(caps, "alter_add", pk_unique_only)
    assert_scalars(caps, {
        "fk_actions": False,
        "transactional_ddl": False,
        "indexes": True,
        "identity": True,
        "comments": False,
        "alter_type": True,
        "rename_column": True,
    })
    assert_base_fields(caps)


def test_fabric_capabilities():
    caps = caps_of("fabric")
    assert_modes(caps, {
        "primary_key": ["informational"],
        "unique": ["informational"],
        "foreign_key": ["informational"],
        "check": [],
    })
    assert_defaults(caps, {
        "primary_key": "informational",
        "unique": "informational",
        "foreign_key": "informational",
        "check": "test",
    })
    assert_flags(caps, "inline", {k: False for k in KINDS})
    assert_flags(caps, "alter_add", {
        "primary_key": True,
        "unique": True,
        "foreign_key": True,
        "check": False,
    })
    assert_scalars(caps, {
        "fk_actions": False,
        "transactional_ddl": False,
        "indexes": False,
        "identity": False,
        "comments": False,
        "alter_type": False,
        "rename_column": False,
    })
    assert_base_fields(caps)


@pytest.mark.parametrize("variant", ["sqlserver", "synapse", "fabric"])
def test_max_identifier_length_128(variant):
    assert field(caps_of(variant), "max_identifier_length") == 128