# hotdocs-criterion: sha256:ee0bcbe4d0f008218cb40f39bd73584e86d601f1984514bc327939b5f5c27245
"""AC-MAN-006: new_metadata() and dmt_version() (covers R-MAN-006)."""

import re
import uuid
from datetime import datetime, timezone

import manifest_types


GENERATED_AT_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _assert_uuid4(text):
    assert isinstance(text, str)
    parsed = uuid.UUID(text)
    assert parsed.version == 4
    assert str(parsed) == text.lower()


def test_dmt_version_returns_package_version():
    assert manifest_types.dmt_version() == "0.1.0a4"


def test_new_metadata_twice():
    before = datetime.now(timezone.utc).replace(microsecond=0)
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()
    after = datetime.now(timezone.utc).replace(microsecond=0)

    ids = []
    for meta in (first, second):
        assert field(meta, "dmt_schema_version") == 1
        assert field(meta, "dmt_version") == "0.1.0a4"

        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert GENERATED_AT_RE.match(generated_at), generated_at
        stamp = datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        assert before <= stamp <= after

        invocation_id = field(meta, "invocation_id")
        _assert_uuid4(invocation_id)
        ids.append(invocation_id)

    assert ids[0] != ids[1]
    assert manifest_types.dmt_version() == "0.1.0a4"