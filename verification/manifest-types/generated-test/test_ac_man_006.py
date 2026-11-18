# hotdocs-criterion: sha256:f025212c32a1c4ebab35f1a9c10fcac92eebfa4ea3695d074df743123e9456f0
import re
import uuid
from datetime import datetime, timezone

import manifest_types


TIMESTAMP_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _assert_uuid4(text):
    assert isinstance(text, str)
    parsed = uuid.UUID(text)
    assert parsed.version == 4
    assert str(parsed) == text.lower()


def test_ac_man_006_new_metadata_twice():
    before = datetime.now(timezone.utc).replace(microsecond=0)
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()
    after = datetime.now(timezone.utc).replace(microsecond=0)

    assert isinstance(first, dict)
    assert isinstance(second, dict)

    for meta in (first, second):
        assert set(meta.keys()) == {
            "dmt_schema_version",
            "dmt_version",
            "generated_at",
            "invocation_id",
        }
        schema_version = field(meta, "dmt_schema_version")
        assert schema_version == 1
        assert not isinstance(schema_version, bool)
        assert field(meta, "dmt_version") == "0.1.0"
        assert field(meta, "dmt_version") == manifest_types.dmt_version()

        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert TIMESTAMP_RE.match(generated_at), generated_at
        stamp = datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        assert before <= stamp <= after

        _assert_uuid4(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")