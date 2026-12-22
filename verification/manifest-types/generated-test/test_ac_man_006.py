# hotdocs-criterion: sha256:8d326bd12808c6b1460b19c06e983cb169a799f3c3226bd0236977f4dfc96c62
"""AC-MAN-006: new_metadata() and dmt_version() (covers R-MAN-006)."""

import re
import uuid
from datetime import datetime, timezone

import manifest_types


GENERATED_AT_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def assert_uuid4_string(value):
    assert isinstance(value, str), "invocation_id must be a string, got %r" % (value,)
    parsed = uuid.UUID(value)
    assert parsed.version == 4, "invocation_id %r is not a UUID4" % (value,)
    assert str(parsed) == value.lower(), "invocation_id %r is not a canonical UUID string" % (value,)


def test_new_metadata_called_twice_and_dmt_version():
    before = datetime.now(timezone.utc).replace(microsecond=0)
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()
    after = datetime.now(timezone.utc).replace(microsecond=0)

    for meta in (first, second):
        assert field(meta, "dmt_schema_version") == 1
        assert field(meta, "dmt_version") == "0.1.0a6"

        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert GENERATED_AT_RE.match(generated_at), generated_at

        stamp = datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        assert before <= stamp <= after, (before, stamp, after)

        assert_uuid4_string(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")

    assert manifest_types.dmt_version() == "0.1.0a6"


def test_new_metadata_has_exactly_the_documented_keys():
    meta = manifest_types.new_metadata()
    if isinstance(meta, dict):
        assert set(meta.keys()) == {
            "dmt_schema_version",
            "dmt_version",
            "generated_at",
            "invocation_id",
        }