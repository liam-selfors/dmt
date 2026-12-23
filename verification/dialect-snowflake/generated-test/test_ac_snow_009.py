# hotdocs-criterion: sha256:74362550de02515b9ad0b8a741afd94855dc5984426ad77897b425f029823cab
"""AC-SNOW-009: dialect() capabilities are exactly the Snowflake mapping's."""

import dialect_snowflake


KINDS = ("primary_key", "unique", "foreign_key", "check")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def per_kind(value):
    result = {kind: field(value, kind) for kind in KINDS}
    if isinstance(value, dict):
        assert set(value.keys()) == set(KINDS)
    return result


def test_snowflake_capabilities_are_exact():
    d = dialect_snowflake.dialect()
    caps = field(d, "capabilities")

    modes = per_kind(field(caps, "modes"))
    assert {k: list(v) for k, v in modes.items()} == {
        "primary_key": ["informational"],
        "unique": ["informational"],
        "foreign_key": ["informational"],
        "check": ["native"],
    }

    defaults = per_kind(field(caps, "defaults"))
    assert defaults == {
        "primary_key": "informational",
        "unique": "informational",
        "foreign_key": "informational",
        "check": "test",
    }

    inline = per_kind(field(caps, "inline"))
    assert inline == {
        "primary_key": True,
        "unique": True,
        "foreign_key": True,
        "check": True,
    }

    alter_add = per_kind(field(caps, "alter_add"))
    assert alter_add == {
        "primary_key": True,
        "unique": True,
        "foreign_key": True,
        "check": True,
    }

    expected_scalars = {
        "fk_actions": False,
        "transactional_ddl": False,
        "indexes": False,
        "identity": True,
        "comments": True,
        "grants": True,
        "rename_column": True,
        "rename_table": True,
        "alter_type": True,
        "constraint_names": True,
        "drop_constraint": True,
        "index_blocks_alter": False,
        "not_valid": False,
        "max_identifier_length": 255,
    }
    for name, expected in expected_scalars.items():
        actual = field(caps, name)
        assert actual == expected, (name, actual, expected)
        if isinstance(expected, bool):
            assert isinstance(actual, bool), (name, actual)