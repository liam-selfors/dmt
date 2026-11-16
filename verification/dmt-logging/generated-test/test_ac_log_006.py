import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _lines(buf):
    return [ln for ln in buf.getvalue().splitlines() if ln.strip()]


def test_sensitive_field_names_redacted_case_insensitively_and_nested():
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
    assert len(lines) == 1, lines
    record = json.loads(lines[0])

    assert record["Password"] == "***"
    assert isinstance(record["creds"], dict)
    assert record["creds"]["user"] == "u"
    assert isinstance(record["creds"]["nested"], dict)
    assert record["creds"]["nested"]["token"] == "***"

    # The raw secret values never appear in the output line.
    assert "p1" not in lines[0]
    assert "t1" not in lines[0]