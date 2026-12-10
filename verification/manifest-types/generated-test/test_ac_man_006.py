# hotdocs-criterion: sha256:153d4553d54351b614d4583955bec568ff71b91f1b59c9d4a63645314cedf1a2
"""AC-MAN-006: new_metadata() returns schema version 1, dmt_version "0.1.0a1",
a whole-second UTC generated_at, and a fresh UUID4 invocation_id per call.

Covers: R-MAN-006
"""

import re
import uuid

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


GENERATED_AT_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def _assert_uuid4_string(value):
    assert isinstance(value, str), repr(value)
    parsed = uuid.UUID(value)
    assert parsed.version == 4, repr(value)
    assert parsed.variant == uuid.RFC_4122, repr(value)
    assert str(parsed) == value.lower(), repr(value)


def test_ac_man_006_new_metadata_twice():
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()

    for meta in (first, second):
        assert field(meta, "dmt_schema_version") == 1
        assert field(meta, "dmt_version") == "0.1.0a1"
        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str), repr(generated_at)
        assert GENERATED_AT_RE.match(generated_at), repr(generated_at)
        _assert_uuid4_string(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")