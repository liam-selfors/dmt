# hotdocs-criterion: sha256:f15c54cbb92036879e20f7a9384096de2707c219dc93e43f9ce3fd3d65b8344a
import dataclasses

import dialect_snowflake


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def to_plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {k: to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    return value


KINDS = ("primary_key", "unique", "foreign_key", "check")

EXPECTED = {
    "modes": {
        "primary_key": ["informational"],
        "unique": ["informational"],
        "foreign_key": ["informational"],
        "check": [],
    },
    "defaults": {
        "primary_key": "informational",
        "unique": "informational",
        "foreign_key": "informational",
        "check": "test",
    },
    "inline": {
        "primary_key": True,
        "unique": True,
        "foreign_key": True,
        "check": False,
    },
    "alter_add": {
        "primary_key": True,
        "unique": True,
        "foreign_key": True,
        "check": False,
    },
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


def test_snowflake_capabilities_exact():
    d = dialect_snowflake.dialect()
    caps = field(d, "capabilities")

    # Per-field checks via dual access
    for name in ("modes", "defaults", "inline", "alter_add"):
        group = field(caps, name)
        for kind in KINDS:
            actual = field(group, kind)
            expected = EXPECTED[name][kind]
            if isinstance(expected, list):
                assert list(actual) == expected, (name, kind, actual)
            else:
                assert actual == expected, (name, kind, actual)
                assert type(actual) is type(expected), (name, kind, actual)

    for name in (
        "fk_actions",
        "transactional_ddl",
        "indexes",
        "identity",
        "comments",
        "grants",
        "rename_column",
        "rename_table",
        "alter_type",
        "constraint_names",
        "drop_constraint",
        "index_blocks_alter",
        "max_identifier_length",
    ):
        actual = field(caps, name)
        assert actual == EXPECTED[name], (name, actual)
        assert type(actual) is type(EXPECTED[name]), (name, actual)

    assert field(caps, "dialect") == "snowflake"

    # Exactness: no extra or missing fields, no extra kinds
    plain = to_plain(caps)
    assert isinstance(plain, dict)
    assert set(plain.keys()) == set(EXPECTED.keys()) | {"dialect"}
    for name in ("modes", "defaults", "inline", "alter_add"):
        assert set(plain[name].keys()) == set(KINDS), (name, plain[name])
    without_dialect = {k: v for k, v in plain.items() if k != "dialect"}
    assert without_dialect == EXPECTED