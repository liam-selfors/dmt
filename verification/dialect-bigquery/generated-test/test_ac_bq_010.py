# hotdocs-criterion: sha256:69d94cd03a47316fbecb5f55d83bff40d4863c1cab36e6f30604fd8b1dd4b68f
import pytest

import dialect_bigquery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


KINDS = ("primary_key", "unique", "foreign_key", "check")


def per_kind(value):
    return {kind: field(value, kind) for kind in KINDS}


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

    expected_flags = {
        "primary_key": True,
        "unique": False,
        "foreign_key": True,
        "check": False,
    }
    assert per_kind(field(caps, "inline")) == expected_flags
    assert per_kind(field(caps, "alter_add")) == expected_flags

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
        "max_identifier_length": 300,
    }
    for name, expected in expected_scalars.items():
        actual = field(caps, name)
        assert actual == expected, name
        if isinstance(expected, bool):
            assert isinstance(actual, bool), name

    with pytest.raises(ValueError) as excinfo:
        dialect_bigquery.dialect("x")
    assert "x" in str(excinfo.value)