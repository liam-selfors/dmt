# hotdocs-criterion: sha256:012f41492cc514d7d1c072051ded586c8dcadad742ace4e8623128ac62f9ad86
import io
import json

import pytest

import dmt_logging


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _lines(buf):
    return [line for line in buf.getvalue().splitlines() if line.strip()]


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

    lines = _lines(buf)
    assert len(lines) == 1, "expected exactly one log line, got: " + repr(lines)
    record = json.loads(lines[0])

    assert field(record, "Password") == "***"

    creds = field(record, "creds")
    assert isinstance(creds, dict)
    assert field(creds, "user") == "u"

    nested = field(creds, "nested")
    assert isinstance(nested, dict)
    assert field(nested, "token") == "***"

    raw = buf.getvalue()
    assert "p1" not in raw
    assert "t1" not in raw