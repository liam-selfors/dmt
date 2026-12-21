# hotdocs-criterion: sha256:ac38a001a1040988d1b951abe998771459a9da76d8efd57f68f6dc52b9cd31a9
import re
import uuid
from datetime import datetime, timezone

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


GENERATED_AT_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def _is_uuid4_string(value):
    if not isinstance(value, str):
        return False
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    if parsed.version != 4:
        return False
    return str(parsed) == value.lower()


def test_ac_man_006_new_metadata_and_dmt_version():
    before = datetime.now(timezone.utc).replace(microsecond=0)
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()
    after = datetime.now(timezone.utc).replace(microsecond=0)

    for meta in (first, second):
        assert field(meta, "dmt_schema_version") == 1
        assert field(meta, "dmt_version") == "0.1.0a3"

        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert GENERATED_AT_RE.match(generated_at), generated_at
        stamp = datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        assert before <= stamp <= after

        invocation_id = field(meta, "invocation_id")
        assert _is_uuid4_string(invocation_id), invocation_id

    assert field(first, "invocation_id") != field(second, "invocation_id")

    assert manifest_types.dmt_version() == "0.1.0a3"