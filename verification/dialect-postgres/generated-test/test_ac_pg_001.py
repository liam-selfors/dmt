# hotdocs-criterion: sha256:385e13c5adebe42005c76fdd360161c020db79bd78f7652309e5ecb204cf6b55
import pytest

import dialect_postgres


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_dialect_default_is_postgres():
    d = dialect_postgres.dialect()
    assert field(d, "name") == "postgres"
    assert field(d, "variant") is None
    caps = field(d, "capabilities")
    assert field(caps, "dialect") == "postgres"
    modes = field(caps, "modes")
    assert list(field(modes, "foreign_key")) == ["native"]


def test_dialect_returns_postgres_dialect_instance():
    d = dialect_postgres.dialect()
    assert isinstance(d, dialect_postgres.PostgresDialect)


def test_dialect_with_variant_raises_value_error():
    with pytest.raises(ValueError):
        dialect_postgres.dialect("x")