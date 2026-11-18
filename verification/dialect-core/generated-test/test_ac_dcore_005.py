# hotdocs-criterion: sha256:9f248086d7061b8de6b7ee36e4abfbf28b89bbcd014b4af15193cd8248137570
import pytest

import dialect_core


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


def test_reserved_contains_order():
    reserved = dialect_core.BaseDialect.RESERVED
    assert isinstance(reserved, frozenset)
    assert "ORDER" in reserved