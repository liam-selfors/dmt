# hotdocs-criterion: sha256:27d55b9531f9655aab1d232d9cd293f172e034b5d2dbf2a0e065e9f420a177a4
import pytest

import type_system


INVALID_TEXTS = [
    "integer(4)",
    "decimal(39,2)",
    "decimal(5,6)",
    "string(0)",
    "array<integer",
    "struct<a: int, A: int>",
    "struct<>",
    "foo",
    "integer extra",
]


def test_type_parse_error_is_value_error():
    assert issubclass(type_system.TypeParseError, ValueError)


@pytest.mark.parametrize("text", INVALID_TEXTS)
def test_parse_type_rejects_invalid_text(text):
    with pytest.raises(type_system.TypeParseError) as excinfo:
        type_system.parse_type(text)
    assert isinstance(excinfo.value, ValueError)
    assert text in str(excinfo.value)