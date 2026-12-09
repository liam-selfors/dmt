# hotdocs-criterion: sha256:85296f761af0299067d64f6d0cf1523417645b495bcb8e9cf6ab2467d77e3983
import pytest

import dialect_postgres


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_default_dialect_is_postgres():
    d = dialect_postgres.dialect()
    assert field(d, "name") == "postgres"
    caps = field(d, "capabilities")
    assert field(caps, "dialect") == "postgres"
    modes = field(caps, "modes")
    assert list(field(modes, "foreign_key")) == ["native"]


def test_non_none_variant_raises_value_error():
    with pytest.raises(ValueError):
        dialect_postgres.dialect("x")