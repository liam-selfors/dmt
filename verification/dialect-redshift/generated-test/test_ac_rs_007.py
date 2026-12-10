# hotdocs-criterion: sha256:c4b1a614544c2092ff1bb9c0f71b691acf4f81f0ab371470c7dca9eef25c372b
"""AC-RS-007: dialect() capabilities are exactly the Redshift capability matrix (R-RS-001)."""

import dialect_redshift


KINDS = ("primary_key", "unique", "foreign_key", "check")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_mapping(value):
    """Read a per-kind mapping as a plain dict using dual access."""
    if isinstance(value, dict):
        return dict(value)
    return {k: getattr(value, k) for k in KINDS}


def capabilities():
    d = dialect_redshift.dialect()
    return field(d, "capabilities")


def test_modes_exact():
    caps = capabilities()
    modes = as_mapping(field(caps, "modes"))
    assert set(modes.keys()) == set(KINDS)
    assert list(modes["primary_key"]) == ["informational"]
    assert list(modes["unique"]) == ["informational"]
    assert list(modes["foreign_key"]) == ["informational"]
    assert list(modes["check"]) == []


def test_defaults_exact():
    caps = capabilities()
    defaults = as_mapping(field(caps, "defaults"))
    assert set(defaults.keys()) == set(KINDS)
    assert defaults == {
        "primary_key": "informational",
        "unique": "informational",
        "foreign_key": "informational",
        "check": "test",
    }


def test_inline_exact():
    caps = capabilities()
    inline = as_mapping(field(caps, "inline"))
    assert set(inline.keys()) == set(KINDS)
    assert inline["primary_key"] is True
    assert inline["unique"] is True
    assert inline["foreign_key"] is True
    assert inline["check"] is False


def test_alter_add_exact():
    caps = capabilities()
    alter_add = as_mapping(field(caps, "alter_add"))
    assert set(alter_add.keys()) == set(KINDS)
    assert alter_add["primary_key"] is True
    assert alter_add["unique"] is True
    assert alter_add["foreign_key"] is True
    assert alter_add["check"] is False


def test_scalar_capabilities_exact():
    caps = capabilities()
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
    }
    for name, value in expected.items():
        actual = field(caps, name)
        assert actual is value, name + ": expected " + repr(value) + ", got " + repr(actual)
    max_len = field(caps, "max_identifier_length")
    assert not isinstance(max_len, bool)
    assert max_len == 127


def test_dialect_name_in_capabilities():
    caps = capabilities()
    assert field(caps, "dialect") == "redshift"