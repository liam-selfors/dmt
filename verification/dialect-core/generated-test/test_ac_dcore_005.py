# hotdocs-criterion: sha256:750f8f13f3c7ce0c0d3ca1866f2c88a12a84cc590a122404ffb1a437a9cc4bab
"""AC-DCORE-005: BaseDialect quote_identifier and render_type behaviour."""

import pytest

import dialect_core


NAMES = ["customer", "order", "my col", 'a"b']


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