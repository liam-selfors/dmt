# hotdocs-criterion: sha256:a17a102c66e1e62f21c33f8062d8a5cda8f6fff32dca8ecf9e9ed9fb3e888d64
"""AC-DCORE-005: BaseDialect quote_identifier and render_type (R-DCORE-005)."""

import pytest

import dialect_core


NAMES = ["customer", "order", "my col", 'a"b']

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

TYPES = {
    "string(20)": "VARCHAR(20)",
    "decimal(10,2)": "DECIMAL(10,2)",
    "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
    "float64": "DOUBLE PRECISION",
}


@pytest.fixture
def unquoted():
    return dialect_core.BaseDialect(quoting=False)


@pytest.fixture
def quoted():
    return dialect_core.BaseDialect(quoting=True)


@pytest.mark.parametrize("name", NAMES)
def test_quote_identifier_without_quoting(unquoted, name):
    assert unquoted.quote_identifier(name) == EXPECTED_UNQUOTED[name]


@pytest.mark.parametrize("name", NAMES)
def test_quote_identifier_with_quoting(quoted, name):
    assert quoted.quote_identifier(name) == EXPECTED_QUOTED[name]


def test_customer_quoted_only_with_quoting(unquoted, quoted):
    assert unquoted.quote_identifier("customer") == "customer"
    assert quoted.quote_identifier("customer") == '"customer"'


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("type_text", sorted(TYPES))
def test_render_type(quoting, type_text):
    dialect = dialect_core.BaseDialect(quoting=quoting)
    assert dialect.render_type(type_text) == TYPES[type_text]


@pytest.mark.parametrize("quoting", [False, True])
def test_render_type_geography_unsupported(quoting):
    dialect = dialect_core.BaseDialect(quoting=quoting)
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.render_type("geography")


def test_unsupported_operation_is_value_error():
    assert issubclass(dialect_core.UnsupportedOperation, ValueError)