# hotdocs-criterion: sha256:836be3566df20a85bb52765f556da8771420114c89ebe3dffd1dfef5db33cc0b
"""AC-BQ-010: the BigQuery dialect's exact capability matrix, and an unknown
variant raising ValueError naming the variant (R-BQ-001)."""

import pytest

import dialect_bigquery


KINDS = ("primary_key", "unique", "foreign_key", "check")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def d():
    return dialect_bigquery.dialect()


def test_capabilities_modes(d):
    caps = field(d, "capabilities")
    modes = field(caps, "modes")
    expected = {
        "primary_key": ["informational"],
        "unique": [],
        "foreign_key": ["informational"],
        "check": [],
    }
    for kind in KINDS:
        assert list(field(modes, kind)) == expected[kind], kind


def test_capabilities_defaults(d):
    caps = field(d, "capabilities")
    defaults = field(caps, "defaults")
    expected = {
        "primary_key": "informational",
        "unique": "test",
        "foreign_key": "informational",
        "check": "test",
    }
    for kind in KINDS:
        assert field(defaults, kind) == expected[kind], kind


def test_capabilities_inline_and_alter_add(d):
    caps = field(d, "capabilities")
    expected = {
        "primary_key": True,
        "unique": False,
        "foreign_key": True,
        "check": False,
    }
    for group in ("inline", "alter_add"):
        value = field(caps, group)
        for kind in KINDS:
            assert field(value, kind) is expected[kind], (group, kind)


def test_capabilities_flags(d):
    caps = field(d, "capabilities")
    expected = {
        "fk_actions": False,
        "transactional_ddl": False,
        "indexes": False,
        "identity": False,
        "comments": True,
        "grants": True,
        "rename_column": True,
        "rename_table": True,
        "alter_type": True,
        "constraint_names": False,
        "drop_constraint": True,
        "index_blocks_alter": False,
        "not_valid": False,
    }
    for name, want in expected.items():
        assert field(caps, name) is want, name
    max_len = field(caps, "max_identifier_length")
    assert not isinstance(max_len, bool)
    assert max_len == 300


def test_unknown_variant_raises_value_error_naming_it():
    with pytest.raises(ValueError) as excinfo:
        dialect_bigquery.dialect("x")
    assert "x" in str(excinfo.value)