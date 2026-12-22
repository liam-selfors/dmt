# hotdocs-criterion: sha256:e3f94de70cb01dde82881adf3c39f54c081352c6f4b5251f83002f92900482f7
import re
import uuid

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TIMESTAMP_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def _assert_uuid4(text):
    assert isinstance(text, str)
    parsed = uuid.UUID(text)
    assert parsed.version == 4
    assert str(parsed) == text.lower()


def test_ac_man_006_new_metadata_twice():
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()

    for meta in (first, second):
        assert field(meta, "dmt_schema_version") == 1
        assert field(meta, "dmt_version") == "0.1.0a7"
        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert TIMESTAMP_RE.match(generated_at), generated_at
        _assert_uuid4(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")

    assert manifest_types.dmt_version() == "0.1.0a7"