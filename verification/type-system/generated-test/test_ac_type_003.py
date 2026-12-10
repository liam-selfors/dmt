# hotdocs-criterion: sha256:60b850c85e090d15524bd206ead4dd62fc62a47dc3114cd3264a2b24d4cfa34d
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
    err = excinfo.value
    assert isinstance(err, ValueError)
    assert text in str(err), (
        "TypeParseError message " + repr(str(err)) + " does not contain " + repr(text)
    )