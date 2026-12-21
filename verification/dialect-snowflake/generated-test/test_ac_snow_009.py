# hotdocs-criterion: sha256:4b9b62ff2bfaec5930c395fbbebe767a2037c4cb8954914364e8a748847812ac
import dataclasses

import dialect_snowflake


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def capability_names(caps):
    if isinstance(caps, dict):
        return set(caps.keys())
    if dataclasses.is_dataclass(caps):
        return {f.name for f in dataclasses.fields(caps)}
    return set(vars(caps).keys())


KINDS = ("primary_key", "unique", "foreign_key", "check")

EXPECTED_MODES = {
    "primary_key": ["informational"],
    "unique": ["informational"],
    "foreign_key": ["informational"],
    "check": ["native"],
}

EXPECTED_DEFAULTS = {
    "primary_key": "informational",
    "unique": "informational",
    "foreign_key": "informational",
    "check": "test",
}

EXPECTED_INLINE = {
    "primary_key": True,
    "unique": True,
    "foreign_key": True,
    "check": True,
}

EXPECTED_ALTER_ADD = {
    "primary_key": True,
    "unique": True,
    "foreign_key": True,
    "check": True,
}

EXPECTED_SCALARS = {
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
    "max_identifier_length": 255,
}


def as_plain_dict(mapping):
    if isinstance(mapping, dict):
        return dict(mapping)
    if dataclasses.is_dataclass(mapping):
        return {f.name: getattr(mapping, f.name) for f in dataclasses.fields(mapping)}
    return dict(vars(mapping))


def test_ac_snow_009_capabilities_exact():
    d = dialect_snowflake.dialect()
    caps = field(d, "capabilities")

    expected_fields = {"dialect", "modes", "defaults", "inline", "alter_add"} | set(
        EXPECTED_SCALARS
    )
    assert capability_names(caps) == expected_fields

    assert field(caps, "dialect") == "snowflake"

    modes = as_plain_dict(field(caps, "modes"))
    assert set(modes.keys()) == set(KINDS)
    for kind in KINDS:
        assert list(modes[kind]) == EXPECTED_MODES[kind], kind

    defaults = as_plain_dict(field(caps, "defaults"))
    assert defaults == EXPECTED_DEFAULTS

    inline = as_plain_dict(field(caps, "inline"))
    assert set(inline.keys()) == set(KINDS)
    for kind in KINDS:
        assert inline[kind] is True, kind
    assert inline == EXPECTED_INLINE

    alter_add = as_plain_dict(field(caps, "alter_add"))
    assert set(alter_add.keys()) == set(KINDS)
    for kind in KINDS:
        assert alter_add[kind] is True, kind
    assert alter_add == EXPECTED_ALTER_ADD

    for name, expected in EXPECTED_SCALARS.items():
        actual = field(caps, name)
        if isinstance(expected, bool):
            assert actual is expected, name
        else:
            assert not isinstance(actual, bool), name
            assert actual == expected, name