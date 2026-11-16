import re
import uuid
from datetime import datetime, timezone

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TS_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def _assert_uuid4(s):
    assert isinstance(s, str)
    parsed = uuid.UUID(s)
    assert parsed.version == 4
    assert str(parsed) == s.lower()


def test_new_metadata_twice_yields_valid_distinct_metadata():
    before = datetime.now(timezone.utc).replace(microsecond=0)
    m1 = manifest_types.new_metadata()
    m2 = manifest_types.new_metadata()
    after = datetime.now(timezone.utc).replace(microsecond=0)

    for m in (m1, m2):
        assert field(m, "dmt_schema_version") == 1
        assert field(m, "dmt_version") == "0.1.0"
        ts = field(m, "generated_at")
        assert isinstance(ts, str)
        assert TS_RE.match(ts), ts
        parsed = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        assert before <= parsed <= after
        _assert_uuid4(field(m, "invocation_id"))

    assert field(m1, "invocation_id") != field(m2, "invocation_id")


def test_new_metadata_has_exactly_documented_keys():
    m = manifest_types.new_metadata()
    if isinstance(m, dict):
        assert set(m.keys()) == {
            "dmt_schema_version",
            "dmt_version",
            "generated_at",
            "invocation_id",
        }
    assert field(m, "dmt_version") == manifest_types.dmt_version()