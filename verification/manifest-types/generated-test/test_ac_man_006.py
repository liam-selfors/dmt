# hotdocs-criterion: sha256:2a726e069afba52928983f6c21ef9d7e6998e74dbe9f7156f3c43a00d52712cc
import re
import uuid

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


GENERATED_AT_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def _assert_uuid4(text):
    assert isinstance(text, str), "invocation_id must be a string, got " + repr(type(text))
    parsed = uuid.UUID(text)
    assert parsed.version == 4, "invocation_id is not a UUID4: " + repr(text)
    assert str(parsed) == text.lower(), "invocation_id is not a canonical UUID string: " + repr(text)


def test_ac_man_006_new_metadata_and_dmt_version():
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()

    for meta in (first, second):
        schema_version = field(meta, "dmt_schema_version")
        assert schema_version == 1
        assert isinstance(schema_version, int) and not isinstance(schema_version, bool)

        assert field(meta, "dmt_version") == "0.1.0a7"

        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert GENERATED_AT_RE.match(generated_at), (
            "generated_at has wrong format: " + repr(generated_at)
        )

        _assert_uuid4(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")

    assert manifest_types.dmt_version() == "0.1.0a7"