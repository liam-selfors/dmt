# hotdocs-criterion: sha256:143b2091f76fad8aefa57ca997cf3e8ea6f9b9acbf99863351d91248474cace3
import pytest

import type_system


CASES = [
    ("varchar(20)", "string(20)"),
    ("NUMBER(12,4)", "decimal(12,4)"),
    ("int64", "bigint"),
    ("double", "float64"),
    ("timestamptz", "timestamp_tz"),
    ("jsonb", "json"),
    ("varbinary(16)", "binary(16)"),
    ("nchar(3)", "char(3)"),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_alias_round_trips_to_canonical(text, expected):
    parsed = type_system.parse_type(text)
    assert type_system.format_type(parsed) == expected


def test_all_aliases_produce_expected_outputs_in_order():
    outputs = [type_system.format_type(type_system.parse_type(t)) for t, _ in CASES]
    assert outputs == [e for _, e in CASES]