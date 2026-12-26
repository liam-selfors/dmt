# hotdocs-criterion: sha256:d7047a0d1947db54c8ac68bed0105e45f2dd12079c1d179e24616bcd4e9d8d89
"""AC-DCORE-005: BaseDialect quote_identifier and render_type behaviour."""

import pytest

import dialect_core


NAMES = ["customer", "order", "my col", 'a"b']
TYPES = ["string(20)", "decimal(10,2)", "timestamp_tz", "float64"]


def test_quote_identifier_without_quoting():
    d = dialect_core.BaseDialect(quoting=False)
    assert d.quote_identifier("customer") == "customer"
    assert d.quote_identifier("order") == '"order"'
    assert d.quote_identifier("my col") == '"my col"'
    assert d.quote_identifier('a"b') == '"a""b"'


def test_quote_identifier_with_quoting():
    d = dialect_core.BaseDialect(quoting=True)
    assert d.quote_identifier("customer") == '"customer"'
    assert d.quote_identifier("order") == '"order"'
    assert d.quote_identifier("my col") == '"my col"'
    assert d.quote_identifier('a"b') == '"a""b"'


@pytest.mark.parametrize("quoting", [False, True])
def test_render_type(quoting):
    d = dialect_core.BaseDialect(quoting=quoting)
    assert d.render_type("string(20)") == "VARCHAR(20)"
    assert d.render_type("decimal(10,2)") == "DECIMAL(10,2)"
    assert d.render_type("timestamp_tz") == "TIMESTAMP WITH TIME ZONE"
    assert d.render_type("float64") == "DOUBLE PRECISION"


@pytest.mark.parametrize("quoting", [False, True])
def test_render_type_geography_unsupported(quoting):
    d = dialect_core.BaseDialect(quoting=quoting)
    with pytest.raises(dialect_core.UnsupportedOperation):
        d.render_type("geography")


def test_unsupported_operation_is_value_error():
    assert issubclass(dialect_core.UnsupportedOperation, ValueError)