# hotdocs-criterion: sha256:961a0eff3407a26e02948219cfb92430b139ee099444f42e1088025559f33266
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

EXPECTED_TYPES = {
    "string(20)": "VARCHAR(20)",
    "decimal(10,2)": "DECIMAL(10,2)",
    "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
    "float64": "DOUBLE PRECISION",
}


@pytest.fixture
def plain():
    return dialect_core.BaseDialect(quoting=False)


@pytest.fixture
def quoting():
    return dialect_core.BaseDialect(quoting=True)


@pytest.mark.parametrize("name", IDENTIFIERS)
def test_quote_identifier_without_quoting(plain, name):
    assert plain.quote_identifier(name) == EXPECTED_UNQUOTED[name]


@pytest.mark.parametrize("name", IDENTIFIERS)
def test_quote_identifier_with_quoting(quoting, name):
    assert quoting.quote_identifier(name) == EXPECTED_QUOTED[name]


def test_customer_quoted_only_with_quoting(plain, quoting):
    assert plain.quote_identifier("customer") == "customer"
    assert quoting.quote_identifier("customer") == '"customer"'


@pytest.mark.parametrize("quoting_flag", [False, True])
@pytest.mark.parametrize("type_text", sorted(EXPECTED_TYPES))
def test_render_type(quoting_flag, type_text):
    dialect = dialect_core.BaseDialect(quoting=quoting_flag)
    assert dialect.render_type(type_text) == EXPECTED_TYPES[type_text]


@pytest.mark.parametrize("quoting_flag", [False, True])
def test_render_type_geography_unsupported(quoting_flag):
    dialect = dialect_core.BaseDialect(quoting=quoting_flag)
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.render_type("geography")


def test_unsupported_operation_is_value_error():
    assert issubclass(dialect_core.UnsupportedOperation, ValueError)