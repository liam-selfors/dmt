import re
import uuid
from datetime import datetime, timezone

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TIMESTAMP_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def _assert_uuid4(value):
    assert isinstance(value, str), f"invocation_id must be a str, got {type(value)!r}"
    parsed = uuid.UUID(value)
    assert parsed.version == 4, f"invocation_id {value!r} is not a UUID4"
    assert str(parsed) == value.lower(), f"invocation_id {value!r} is not a canonical UUID string"


def test_new_metadata_called_twice_has_expected_fields_and_distinct_uuid4_ids():
    before = datetime.now(timezone.utc).replace(microsecond=0)
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()
    after = datetime.now(timezone.utc).replace(microsecond=0)

    for meta in (first, second):
        assert field(meta, "dmt_schema_version") == 1
        assert field(meta, "dmt_version") == "0.1.0"

        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert TIMESTAMP_RE.match(generated_at), (
            f"generated_at {generated_at!r} does not match YYYY-MM-DDTHH:MM:SSZ"
        )
        parsed = datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        assert before <= parsed <= after, (
            f"generated_at {generated_at!r} not within [{before}, {after}]"
        )

        _assert_uuid4(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")