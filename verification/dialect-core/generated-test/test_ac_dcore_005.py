# hotdocs-criterion: sha256:7cf41e1c2c8aad00b1ea990a493e9110577a1f019dce689af0370e2279769e5c
import pytest

import dialect_core


def _dialects():
    return {
        False: dialect_core.BaseDialect(quoting=False),
        True: dialect_core.BaseDialect(quoting=True),
    }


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
    d = _dialects()[quoting]
    assert d.render_type("string(20)") == "VARCHAR(20)"
    assert d.render_type("decimal(10,2)") == "DECIMAL(10,2)"
    assert d.render_type("timestamp_tz") == "TIMESTAMP WITH TIME ZONE"
    assert d.render_type("float64") == "DOUBLE PRECISION"


@pytest.mark.parametrize("quoting", [False, True])
def test_render_type_geography_unsupported(quoting):
    d = _dialects()[quoting]
    with pytest.raises(dialect_core.UnsupportedOperation):
        d.render_type("geography")


def test_unsupported_operation_is_value_error():
    assert issubclass(dialect_core.UnsupportedOperation, ValueError)