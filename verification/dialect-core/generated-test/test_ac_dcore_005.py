# hotdocs-criterion: sha256:fbb47c2b8db786d6c0d9974e7ed0f95d5bc018e5766f2f4f5dd0b626ee993e28
"""AC-DCORE-005: BaseDialect quote_identifier and render_type base behaviour.

Covers: R-DCORE-005
"""

import pytest

import dialect_core


@pytest.fixture
def unquoted():
    return dialect_core.BaseDialect(quoting=False)


@pytest.fixture
def quoted():
    return dialect_core.BaseDialect(quoting=True)


@pytest.mark.parametrize(
    "name, expected",
    [
        ("customer", "customer"),
        ("order", '"order"'),
        ("my col", '"my col"'),
        ('a"b', '"a""b"'),
    ],
)
def test_quote_identifier_without_quoting(unquoted, name, expected):
    assert unquoted.quote_identifier(name) == expected


@pytest.mark.parametrize(
    "name, expected",
    [
        ("customer", '"customer"'),
        ("order", '"order"'),
        ("my col", '"my col"'),
        ('a"b', '"a""b"'),
    ],
)
def test_quote_identifier_with_quoting(quoted, name, expected):
    assert quoted.quote_identifier(name) == expected


def test_default_quoting_is_off():
    assert dialect_core.BaseDialect().quote_identifier("customer") == "customer"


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
def test_render_type_geography_raises_unsupported_operation(quoting):
    dialect = dialect_core.BaseDialect(quoting=quoting)
    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.render_type("geography")


def test_unsupported_operation_is_value_error():
    assert issubclass(dialect_core.UnsupportedOperation, ValueError)