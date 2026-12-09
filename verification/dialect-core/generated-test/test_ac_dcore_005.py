# hotdocs-criterion: sha256:b84889ce8fe3e07f06938b1192299f964b5b1a15b3101f62f515828d8fe6d685
"""AC-DCORE-005: BaseDialect quote_identifier and render_type behaviour."""

import pytest

import dialect_core


IDENTIFIERS = ["customer", "order", "my col", 'a"b']

EXPECTED_UNQUOTED = {
    "customer": "customer",
    "order": '"order"',
    "my col": '"my col"',
    'a"b': '"a""b"',
}

EXPECTED_QUOTED = {
    "customer": '"customer"',
    "order": '"order"',
    "my col": '"my col"',
    'a"b': '"a""b"',
}

EXPECTED_TYPES = [
    ("string(20)", "VARCHAR(20)"),
    ("decimal(10,2)", "DECIMAL(10,2)"),
    ("timestamp_tz", "TIMESTAMP WITH TIME ZONE"),
    ("float64", "DOUBLE PRECISION"),
]


@pytest.mark.parametrize("name", IDENTIFIERS)
def test_quote_identifier_without_quoting(name):
    dialect = dialect_core.BaseDialect(quoting=False)
    assert dialect.quote_identifier(name) == EXPECTED_UNQUOTED[name]


@pytest.mark.parametrize("name", IDENTIFIERS)
def test_quote_identifier_with_quoting(name):
    dialect = dialect_core.BaseDialect(quoting=True)
    assert dialect.quote_identifier(name) == EXPECTED_QUOTED[name]


def test_customer_quoted_only_when_quoting_on():
    off = dialect_core.BaseDialect(quoting=False)
    on = dialect_core.BaseDialect(quoting=True)
    assert off.quote_identifier("customer") == "customer"
    assert on.quote_identifier("customer") == '"customer"'


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("type_text,expected", EXPECTED_TYPES)
def test_render_type(quoting, type_text, expected):
    dialect = dialect_core.BaseDialect(quoting=quoting)
    assert dialect.render_type(type_text) == expected


@pytest.mark.parametrize("quoting", [False, True])
def test_render_type_geography_unsupported(quoting):
    dialect = dialect_core.BaseDialect(quoting=quoting)
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.render_type("geography")


def test_unsupported_operation_is_value_error():
    assert issubclass(dialect_core.UnsupportedOperation, ValueError)