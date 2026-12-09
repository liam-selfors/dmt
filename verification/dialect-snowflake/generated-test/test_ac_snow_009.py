# hotdocs-criterion: sha256:a7a4654c58fb3fd57390e8735bcd421f1d79df7683bcfa53b736da5b24e04138
import dialect_snowflake


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


KINDS = ("primary_key", "unique", "foreign_key", "check")


def _caps():
    d = dialect_snowflake.dialect()
    return field(d, "capabilities")


def test_ac_snow_009_modes():
    caps = _caps()
    modes = field(caps, "modes")
    assert {k: list(field(modes, k)) for k in KINDS} == {
        "primary_key": ["informational"],
        "unique": ["informational"],
        "foreign_key": ["informational"],
        "check": ["native"],
    }
    if isinstance(modes, dict):
        assert set(modes.keys()) == set(KINDS)


def test_ac_snow_009_defaults():
    caps = _caps()
    defaults = field(caps, "defaults")
    assert {k: field(defaults, k) for k in KINDS} == {
        "primary_key": "informational",
        "unique": "informational",
        "foreign_key": "informational",
        "check": "test",
    }
    if isinstance(defaults, dict):
        assert set(defaults.keys()) == set(KINDS)


def test_ac_snow_009_inline_and_alter_add():
    caps = _caps()
    for name in ("inline", "alter_add"):
        value = field(caps, name)
        assert {k: field(value, k) for k in KINDS} == {
            "primary_key": True,
            "unique": True,
            "foreign_key": True,
            "check": True,
        }, name
        if isinstance(value, dict):
            assert set(value.keys()) == set(KINDS), name


def test_ac_snow_009_scalar_capabilities():
    caps = _caps()
    expected = {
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
    actual = {name: field(caps, name) for name in expected}
    assert actual == expected
    for name in expected:
        if name == "max_identifier_length":
            assert type(actual[name]) is int
        else:
            assert type(actual[name]) is bool, name