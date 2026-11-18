# hotdocs-criterion: sha256:83feebf5fd72af7b1126e6c98ffd328b09861b2149b0ee46378fcb930b3bfd75
import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _single_record(buf):
    lines = [line for line in buf.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1, "expected exactly one log line, got: " + repr(lines)
    return json.loads(lines[0])


def test_ac_log_006_sensitive_field_names_redacted_at_any_depth():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    dmt_logging.log(
        "info",
        "e",
        "m",
        Password="p1",
        creds={"user": "u", "nested": {"token": "t1"}},
    )

    record = _single_record(buf)

    assert record["event"] == "e"
    assert record["msg"] == "m"

    # Top-level field name matched case-insensitively.
    assert record["Password"] == "***"

    # Non-sensitive nested key is preserved.
    creds = record["creds"]
    assert isinstance(creds, dict)
    assert creds["user"] == "u"

    # Sensitive key nested at depth is redacted.
    nested = creds["nested"]
    assert isinstance(nested, dict)
    assert nested["token"] == "***"

    # Secret values must not leak anywhere in the line.
    raw = buf.getvalue()
    assert "p1" not in raw
    assert "t1" not in raw