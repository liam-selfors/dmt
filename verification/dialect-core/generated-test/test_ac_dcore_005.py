# hotdocs-criterion: sha256:f4c5f0b5b3d8129e94dba08ef927973712c51ca8a77d88a2cae183466c2ac9e3
"""AC-DCORE-005: BaseDialect quote_identifier and render_type behaviour.

Covers R-DCORE-005.
"""

import pytest

import dialect_core


NAMES = ["customer", "order", "my col", 'a"b']


def _expected_quoted(name):
    return '"' + name.replace('"', '""') + '"'


def test_quote_identifier_without_quoting():
    dialect = dialect_core.BaseDialect(quoting=False)
    assert dialect.quote_identifier("customer") == "customer"
    assert dialect.quote_identifier("order") == '"order"'
    assert dialect.quote_identifier("my col") == '"my col"'
    assert dialect.quote_identifier('a"b') == '"a""b"'


def test_quote_identifier_with_quoting():
    dialect = dialect_core.BaseDialect(quoting=True)
    assert dialect.quote_identifier("customer") == '"customer"'
    assert dialect.quote_identifier("order") == '"order"'
    assert dialect.quote_identifier("my col") == '"my col"'
    assert dialect.quote_identifier('a"b') == '"a""b"'
    for name in NAMES:
        assert dialect.quote_identifier(name) == _expected_quoted(name)


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize(
    "type_text, expected",
    [
        ("string(20)", "VARCHAR(20)"),
        ("decimal(10,2)", "DECIMAL(10,2)"),
        ("timestamp_tz", "TIMESTAMP WITH TIME ZONE"),
        ("float64", "DOUBLE PRECISION"),
    ],
)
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