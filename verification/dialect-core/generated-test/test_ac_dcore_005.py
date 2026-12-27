# hotdocs-criterion: sha256:0047958843d036959aa492360eafb8d7d3404ccddf1bef1e8b36be882b8d915b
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
def unquoted():
    return dialect_core.BaseDialect(quoting=False)


@pytest.fixture
def quoted():
    return dialect_core.BaseDialect(quoting=True)


@pytest.mark.parametrize("name", IDENTIFIERS)
def test_quote_identifier_without_quoting(unquoted, name):
    assert unquoted.quote_identifier(name) == EXPECTED_UNQUOTED[name]


@pytest.mark.parametrize("name", IDENTIFIERS)
def test_quote_identifier_with_quoting(quoted, name):
    assert quoted.quote_identifier(name) == EXPECTED_QUOTED[name]


def test_customer_quoted_only_when_quoting_on(unquoted, quoted):
    assert unquoted.quote_identifier("customer") == "customer"
    assert quoted.quote_identifier("customer") == '"customer"'


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("type_text", sorted(EXPECTED_TYPES))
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