# hotdocs-criterion: sha256:f426dfa41ebf6b912fe82a9f9c321babf555d2375c58e2d10acfb2387b91f06f
"""AC-MAN-006: new_metadata() returns a fresh metadata block; dmt_version() is "0.1.0a6"."""

import re
import uuid
from datetime import datetime, timezone

import manifest_types


GENERATED_AT_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _assert_uuid4(text):
    assert isinstance(text, str), "invocation_id must be a string, got %r" % (text,)
    parsed = uuid.UUID(text)
    assert parsed.version == 4, "invocation_id %r is not a UUID4" % (text,)
    assert parsed.variant == uuid.RFC_4122, "invocation_id %r is not RFC 4122" % (text,)
    assert str(parsed) == text.lower(), "invocation_id %r is not a canonical UUID string" % (text,)


def test_new_metadata_twice_and_dmt_version():
    before = datetime.now(timezone.utc).replace(microsecond=0)
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()
    after = datetime.now(timezone.utc).replace(microsecond=0)

    for meta in (first, second):
        schema_version = field(meta, "dmt_schema_version")
        assert schema_version == 1
        assert not isinstance(schema_version, bool)
        assert field(meta, "dmt_version") == "0.1.0a6"

        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert GENERATED_AT_RE.match(generated_at), generated_at
        stamp = datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        assert before <= stamp <= after, (before, stamp, after)

        _assert_uuid4(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")

    assert manifest_types.dmt_version() == "0.1.0a6"