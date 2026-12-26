# hotdocs-criterion: sha256:6ea7924ef458d10d95886661efe655b74df135701e90f5cbc6824fef5b094a92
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

EXPECTED_TYPES = {
    "string(20)": "VARCHAR(20)",
    "decimal(10,2)": "DECIMAL(10,2)",
    "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
    "float64": "DOUBLE PRECISION",
}


@pytest.mark.parametrize("name", NAMES)
def test_quote_identifier_without_quoting(name):
    dialect = dialect_core.BaseDialect(quoting=False)
    assert dialect.quote_identifier(name) == EXPECTED_UNQUOTED[name]


@pytest.mark.parametrize("name", NAMES)
def test_quote_identifier_with_quoting(name):
    dialect = dialect_core.BaseDialect(quoting=True)
    assert dialect.quote_identifier(name) == EXPECTED_QUOTED[name]


def test_customer_quoted_only_with_quoting():
    off = dialect_core.BaseDialect(quoting=False)
    on = dialect_core.BaseDialect(quoting=True)
    assert off.quote_identifier("customer") == "customer"
    assert on.quote_identifier("customer") == '"customer"'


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