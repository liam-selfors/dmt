# hotdocs-criterion: sha256:d611a5f939b5856d047a9e7a6c30608d773b852ef94461188938f05424710a2c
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
@pytest.mark.parametrize("type_text", sorted(EXPECTED_TYPES))
def test_render_type(quoting, type_text):
    dialect = dialect_core.BaseDialect(quoting=quoting)
    assert dialect.render_type(type_text) == EXPECTED_TYPES[type_text]


@pytest.mark.parametrize("quoting", [False, True])
def test_render_type_geography_unsupported(quoting):
    dialect = dialect_core.BaseDialect(quoting=quoting)
    assert issubclass(dialect_core.UnsupportedOperation, ValueError)
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.render_type("geography")