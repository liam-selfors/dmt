# hotdocs-criterion: sha256:442d915d406fec3e3054b15277785ae363d6e4f65e585918a417e96ea09f500b
import re
import uuid
from datetime import datetime, timezone

import manifest_types


GENERATED_AT_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _assert_uuid4(text):
    assert isinstance(text, str), "invocation_id is not a string: " + repr(text)
    parsed = uuid.UUID(text)
    assert parsed.version == 4, "invocation_id is not a UUID4: " + repr(text)
    assert str(parsed) == text.lower(), "invocation_id is not a canonical UUID string: " + repr(text)


def test_ac_man_006_new_metadata_and_dmt_version():
    before = datetime.now(timezone.utc).replace(microsecond=0)
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()
    after = datetime.now(timezone.utc).replace(microsecond=0)

    for meta in (first, second):
        assert field(meta, "dmt_schema_version") == 1
        assert field(meta, "dmt_version") == "0.1.0a5"

        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert GENERATED_AT_RE.match(generated_at), (
            "generated_at has wrong format: " + repr(generated_at)
        )
        stamp = datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        assert before <= stamp <= after, (
            "generated_at is not the current UTC time: " + repr(generated_at)
        )

        _assert_uuid4(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")

    assert manifest_types.dmt_version() == "0.1.0a5"