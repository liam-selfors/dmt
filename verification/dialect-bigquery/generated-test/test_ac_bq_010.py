# hotdocs-criterion: sha256:08e9f245a3583ef065d4c11d4fe5c1a711c7697b1c333cb3f16fc555f4b60977
import pytest

import dialect_bigquery


KINDS = ("primary_key", "unique", "foreign_key", "check")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def per_kind(value):
    return {k: field(value, k) for k in KINDS}


def test_ac_bq_010_capabilities_and_unknown_variant():
    d = dialect_bigquery.dialect()
    caps = field(d, "capabilities")

    modes = per_kind(field(caps, "modes"))
    assert {k: list(v) for k, v in modes.items()} == {
        "primary_key": ["informational"],
        "unique": [],
        "foreign_key": ["informational"],
        "check": [],
    }

    assert per_kind(field(caps, "defaults")) == {
        "primary_key": "informational",
        "unique": "test",
        "foreign_key": "informational",
        "check": "test",
    }

    expected_placement = {
        "primary_key": True,
        "unique": False,
        "foreign_key": True,
        "check": False,
    }
    assert per_kind(field(caps, "inline")) == expected_placement
    assert per_kind(field(caps, "alter_add")) == expected_placement

    expected_flags = {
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
    }
    for name, expected in expected_flags.items():
        actual = field(caps, name)
        assert actual is expected, (name, actual)

    max_len = field(caps, "max_identifier_length")
    assert not isinstance(max_len, bool)
    assert max_len == 300

    with pytest.raises(ValueError) as excinfo:
        dialect_bigquery.dialect("x")
    assert "x" in str(excinfo.value)