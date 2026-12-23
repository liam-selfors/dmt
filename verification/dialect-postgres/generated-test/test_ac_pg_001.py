# hotdocs-criterion: sha256:4aa8775317d33cb286332c79df0fe76365a8ebfee527eb547b0a91a5b9a14045
"""AC-PG-001: dialect() returns a postgres dialect; a variant raises ValueError."""

import pytest

import dialect_postgres


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_dialect_default_is_postgres():
    d = dialect_postgres.dialect()

    assert field(d, "name") == "postgres"

    caps = field(d, "capabilities")
    assert field(caps, "dialect") == "postgres"

    modes = field(caps, "modes")
    assert list(field(modes, "foreign_key")) == ["native"]

    assert field(caps, "not_valid") is True


def test_dialect_with_variant_raises_value_error():
    with pytest.raises(ValueError):
        dialect_postgres.dialect("x")