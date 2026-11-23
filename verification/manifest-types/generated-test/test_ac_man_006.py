# hotdocs-criterion: sha256:9ae9a804876685b4a2829e53c3eb85956dedd07a1fe3f7f92103e30a7f0aad34
import re
import uuid

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


GENERATED_AT_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def _assert_uuid4(text):
    assert isinstance(text, str)
    parsed = uuid.UUID(text)
    assert parsed.version == 4
    assert str(parsed) == text.lower()


def test_ac_man_006_new_metadata_twice():
    first = manifest_types.new_metadata()
    second = manifest_types.new_metadata()

    for meta in (first, second):
        assert field(meta, "dmt_schema_version") == 1
        assert field(meta, "dmt_version") == "0.1.0"
        generated_at = field(meta, "generated_at")
        assert isinstance(generated_at, str)
        assert GENERATED_AT_RE.match(generated_at), generated_at
        _assert_uuid4(field(meta, "invocation_id"))

    assert field(first, "invocation_id") != field(second, "invocation_id")