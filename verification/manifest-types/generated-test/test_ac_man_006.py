# hotdocs-criterion: sha256:3d8890e5f3079332cb7e56b9a62dee85ac779ca9f12edc8b510e5dd8128362a6
import re
import uuid

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TIMESTAMP_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def _assert_uuid4(text):
    assert isinstance(text, str), "invocation_id must be a string, got " + repr(text)
    parsed = uuid.UUID(text)
    assert parsed.version == 4, "invocation_id is not a UUID4: " + repr(text)
    assert str(parsed) == text.lower(), "invocation_id is not a canonical UUID string: " + repr(text)


def test_ac_man_006_new_metadata_and_dmt_version():
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()

    for meta in (first, second):
        assert field(meta, "dmt_schema_version") == 1
        assert field(meta, "dmt_version") == "0.1.0a2"
        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert TIMESTAMP_RE.match(generated_at), "bad generated_at: " + repr(generated_at)
        _assert_uuid4(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")

    assert manifest_types.dmt_version() == "0.1.0a2"