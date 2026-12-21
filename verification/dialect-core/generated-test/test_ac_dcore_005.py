# hotdocs-criterion: sha256:0b9fd8db36610d1b5f4fc54f5143c8bd94a51205f29b74928bf6d7c3e0c67395
"""AC-DCORE-005: BaseDialect quote_identifier and render_type behaviour."""

import pytest

import dialect_core


NAMES = ["customer", "order", "my col", 'a"b']
TYPES = ["string(20)", "decimal(10,2)", "timestamp_tz", "float64"]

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

EXPECTED_TYPES = {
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


def test_quoting_quotes_plain_customer_only_when_on(unquoted, quoted):
    assert unquoted.quote_identifier("customer") == "customer"
    assert quoted.quote_identifier("customer") == '"customer"'


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("type_text", TYPES)
def test_render_type(quoting, type_text):
    dialect = dialect_core.BaseDialect(quoting=quoting)
    assert dialect.render_type(type_text) == EXPECTED_TYPES[type_text]


@pytest.mark.parametrize("quoting", [False, True])
def test_render_type_geography_unsupported(quoting):
    dialect = dialect_core.BaseDialect(quoting=quoting)
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.render_type("geography")


def test_unsupported_operation_is_value_error():
    assert issubclass(dialect_core.UnsupportedOperation, ValueError)