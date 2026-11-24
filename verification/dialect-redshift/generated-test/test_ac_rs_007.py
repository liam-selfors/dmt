# hotdocs-criterion: sha256:e34113990ee4c5c7e0ec055053163fc305d756491aa40122f235be579911c11b
import dataclasses

import dialect_redshift


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


KINDS = ["primary_key", "unique", "foreign_key", "check"]

EXPECTED_MODES = {
    "primary_key": ["informational"],
    "unique": ["informational"],
    "foreign_key": ["informational"],
    "check": [],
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
    "check": False,
}

EXPECTED_ALTER_ADD = {
    "primary_key": True,
    "unique": True,
    "foreign_key": True,
    "check": False,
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
    "max_identifier_length": 127,
}

EXPECTED_FIELD_NAMES = {
    "dialect",
    "modes",
    "defaults",
    "inline",
    "alter_add",
} | set(EXPECTED_SCALARS)


def _field_names(value):
    if isinstance(value, dict):
        return set(value.keys())
    if dataclasses.is_dataclass(value):
        return {f.name for f in dataclasses.fields(value)}
    return None


def _kind_map_keys(value):
    if isinstance(value, dict):
        return set(value.keys())
    if dataclasses.is_dataclass(value):
        return {f.name for f in dataclasses.fields(value)}
    return None


def _caps():
    d = dialect_redshift.dialect()
    return field(d, "capabilities")


def test_capabilities_field_set_is_exact():
    caps = _caps()
    names = _field_names(caps)
    if names is not None:
        assert names == EXPECTED_FIELD_NAMES


def test_capabilities_dialect_name():
    caps = _caps()
    assert field(caps, "dialect") == "redshift"


def test_capabilities_modes():
    caps = _caps()
    modes = field(caps, "modes")
    keys = _kind_map_keys(modes)
    if keys is not None:
        assert keys == set(KINDS)
    for kind in KINDS:
        assert list(field(modes, kind)) == EXPECTED_MODES[kind], kind


def test_capabilities_defaults():
    caps = _caps()
    defaults = field(caps, "defaults")
    keys = _kind_map_keys(defaults)
    if keys is not None:
        assert keys == set(KINDS)
    for kind in KINDS:
        assert field(defaults, kind) == EXPECTED_DEFAULTS[kind], kind


def test_capabilities_inline():
    caps = _caps()
    inline = field(caps, "inline")
    keys = _kind_map_keys(inline)
    if keys is not None:
        assert keys == set(KINDS)
    for kind in KINDS:
        assert field(inline, kind) is EXPECTED_INLINE[kind], kind


def test_capabilities_alter_add():
    caps = _caps()
    alter_add = field(caps, "alter_add")
    keys = _kind_map_keys(alter_add)
    if keys is not None:
        assert keys == set(KINDS)
    for kind in KINDS:
        assert field(alter_add, kind) is EXPECTED_ALTER_ADD[kind], kind


def test_capabilities_scalar_flags():
    caps = _caps()
    for name, expected in EXPECTED_SCALARS.items():
        actual = field(caps, name)
        if isinstance(expected, bool):
            assert actual is expected, name
        else:
            assert actual == expected, name
            assert not isinstance(actual, bool), name