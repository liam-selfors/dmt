# hotdocs-criterion: sha256:32f69c3c5d12746dd9da61586bdf63e945a0a522c89c0bf9d2d97aede9bc7d1b
"""AC-RS-007: dialect() capabilities are exactly the Redshift capability matrix."""

import dataclasses

import dialect_redshift


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_plain(value):
    if isinstance(value, dict):
        return {k: as_plain(v) for k, v in value.items()}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: as_plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, (list, tuple)):
        return [as_plain(v) for v in value]
    return value


KINDS = ("primary_key", "unique", "foreign_key", "check")

EXPECTED = {
    "dialect": "redshift",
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
    "not_valid": False,
    "max_identifier_length": 127,
}


def test_ac_rs_007_capabilities_exact():
    d = dialect_redshift.dialect()
    caps = field(d, "capabilities")

    # Per-kind maps
    for section in ("modes", "defaults", "inline", "alter_add"):
        actual = as_plain(field(caps, section))
        assert isinstance(actual, dict), section
        assert set(actual.keys()) == set(KINDS), (section, actual)
        for kind in KINDS:
            got = actual[kind]
            want = EXPECTED[section][kind]
            if section == "modes":
                assert list(got) == want, (section, kind, got)
            else:
                assert got == want, (section, kind, got)
                assert type(got) is type(want), (section, kind, got)

    # Scalar capabilities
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
        "not_valid",
    ):
        got = field(caps, name)
        assert got is EXPECTED[name], (name, got)

    assert field(caps, "max_identifier_length") == 127

    assert field(caps, "dialect") == "redshift"


def test_ac_rs_007_capabilities_have_no_other_fields():
    caps = dialect_redshift.dialect().capabilities if not isinstance(
        dialect_redshift.dialect(), dict
    ) else dialect_redshift.dialect()["capabilities"]
    plain = as_plain(caps)
    assert isinstance(plain, dict)
    normalized = dict(plain)
    normalized["modes"] = {k: list(v) for k, v in plain["modes"].items()}
    assert normalized == EXPECTED