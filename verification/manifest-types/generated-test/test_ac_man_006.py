# hotdocs-criterion: sha256:6be0b58c57827133dd776bbbeb3d8f867e5aeb145dbbad581f2c13a14a8709fe
import re
import uuid

import manifest_types


GENERATED_AT_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _assert_uuid4(text):
    assert isinstance(text, str)
    parsed = uuid.UUID(text)
    assert parsed.version == 4
    assert str(parsed) == text.lower()


def test_ac_man_006_new_metadata_twice():
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()

    for meta in (first, second):
        schema_version = field(meta, "dmt_schema_version")
        assert schema_version == 1
        assert not isinstance(schema_version, bool)

        assert field(meta, "dmt_version") == "0.1.0"

        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert GENERATED_AT_RE.match(generated_at), generated_at

        _assert_uuid4(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")