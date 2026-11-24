# hotdocs-criterion: sha256:d9c098d6a12b1ed9413a6d720c59b856f7f7fa1d9ec79a6d33d3a233608da8e3
import pytest

import dialect_bigquery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


KINDS = ["primary_key", "unique", "foreign_key", "check"]


def test_ac_bq_010_capabilities_and_unknown_variant():
    d = dialect_bigquery.dialect()
    caps = field(d, "capabilities")

    modes = field(caps, "modes")
    assert {k: list(field(modes, k)) for k in KINDS} == {
        "primary_key": ["informational"],
        "unique": [],
        "foreign_key": ["informational"],
        "check": [],
    }

    defaults = field(caps, "defaults")
    assert {k: field(defaults, k) for k in KINDS} == {
        "primary_key": "informational",
        "unique": "test",
        "foreign_key": "informational",
        "check": "test",
    }

    expected_flags = {
        "primary_key": True,
        "unique": False,
        "foreign_key": True,
        "check": False,
    }
    inline = field(caps, "inline")
    assert {k: field(inline, k) for k in KINDS} == expected_flags
    alter_add = field(caps, "alter_add")
    assert {k: field(alter_add, k) for k in KINDS} == expected_flags

    expected_scalars = {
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
        "max_identifier_length": 300,
    }
    for name, expected in expected_scalars.items():
        actual = field(caps, name)
        if isinstance(expected, bool):
            assert actual is expected, name
        else:
            assert actual == expected, name

    with pytest.raises(ValueError) as excinfo:
        dialect_bigquery.dialect("x")
    assert "x" in str(excinfo.value)