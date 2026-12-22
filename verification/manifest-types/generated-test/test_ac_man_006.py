# hotdocs-criterion: sha256:8ab3c281edf14b739bc78482961d73d6a61fd6ec1d6166fcb5fc583fc26f7567
import re
import uuid

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


GENERATED_AT_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def _assert_uuid4(text):
    assert isinstance(text, str), "invocation_id must be a string, got %r" % (text,)
    parsed = uuid.UUID(text)
    assert parsed.version == 4, "invocation_id %r is not a UUID4" % (text,)
    assert parsed.variant == uuid.RFC_4122, "invocation_id %r has wrong variant" % (text,)


def test_ac_man_006_new_metadata_and_dmt_version():
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()

    for meta in (first, second):
        schema_version = field(meta, "dmt_schema_version")
        assert schema_version == 1
        assert not isinstance(schema_version, bool)

        assert field(meta, "dmt_version") == "0.1.0a5"

        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert GENERATED_AT_RE.match(generated_at), (
            "generated_at %r does not match the required format" % (generated_at,)
        )

        _assert_uuid4(field(meta, "invocation_id"))

    first_id = field(first, "invocation_id")
    second_id = field(second, "invocation_id")
    assert uuid.UUID(first_id) != uuid.UUID(second_id), (
        "two new_metadata() calls returned the same invocation_id %r" % (first_id,)
    )

    assert manifest_types.dmt_version() == "0.1.0a5"