# hotdocs-criterion: sha256:90ca71ca6a1cbb06ae4bba117cce8a1963235891f5e3b8c6f4b55aad1ed7a2b4
import pytest

import dialect_core


IDENTIFIERS = ["customer", "order", "my col", 'a"b']

EXPECTED_UNQUOTED = ["customer", '"order"', '"my col"', '"a""b"']
EXPECTED_QUOTED = ['"customer"', '"order"', '"my col"', '"a""b"']

TYPES = [
    ("string(20)", "VARCHAR(20)"),
    ("decimal(10,2)", "DECIMAL(10,2)"),
    ("timestamp_tz", "TIMESTAMP WITH TIME ZONE"),
    ("float64", "DOUBLE PRECISION"),
]


def test_quote_identifier_without_quoting():
    d = dialect_core.BaseDialect(quoting=False)
    results = [d.quote_identifier(name) for name in IDENTIFIERS]
    assert results == EXPECTED_UNQUOTED


def test_quote_identifier_with_quoting():
    d = dialect_core.BaseDialect(quoting=True)
    results = [d.quote_identifier(name) for name in IDENTIFIERS]
    assert results == EXPECTED_QUOTED


@pytest.mark.parametrize("quoting", [False, True])
def test_render_type(quoting):
    d = dialect_core.BaseDialect(quoting=quoting)
    for logical, physical in TYPES:
        assert d.render_type(logical) == physical


@pytest.mark.parametrize("quoting", [False, True])
def test_render_type_geography_unsupported(quoting):
    d = dialect_core.BaseDialect(quoting=quoting)
    with pytest.raises(dialect_core.UnsupportedOperation):
        d.render_type("geography")