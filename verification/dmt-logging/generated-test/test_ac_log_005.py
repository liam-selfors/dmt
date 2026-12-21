# hotdocs-criterion: sha256:9442585825e9734356982338e77d5a673ad34dc254230b225c24d295d9534f0b
"""AC-LOG-005 (covers R-LOG-005): registered secrets are redacted everywhere.

Given configure(fmt="json", stream=buf) and register_secret("abc"),
  register_secret("hunter22"), register_secret("hunter22-extended")
When log("info", "e", "pw is hunter22-extended and hunter22", detail="abc hunter22") is called
Then the written line contains neither "hunter22" nor "-extended", contains
  "pw is *** and ***", the detail field is "abc ***", and
  redact("x hunter22 y") returns "x *** y"
"""

import io
import json

import pytest

import dmt_logging


@pytest.fixture
def buf():
    dmt_logging.reset()
    stream = io.StringIO()
    dmt_logging.configure(fmt="json", stream=stream)
    dmt_logging.register_secret("abc")
    dmt_logging.register_secret("hunter22")
    dmt_logging.register_secret("hunter22-extended")
    try:
        yield stream
    finally:
        dmt_logging.reset()


def _written_lines(stream):
    return [line for line in stream.getvalue().splitlines() if line.strip()]


def _log(stream):
    dmt_logging.log(
        "info",
        "e",
        "pw is hunter22-extended and hunter22",
        detail="abc hunter22",
    )
    lines = _written_lines(stream)
    assert len(lines) == 1, "expected exactly one written line, got: " + repr(lines)
    return lines[0]


def test_written_line_contains_no_secret(buf):
    line = _log(buf)
    assert "hunter22" not in line
    assert "-extended" not in line
    # Nothing else written to the stream leaks the secret either.
    assert "hunter22" not in buf.getvalue()
    assert "-extended" not in buf.getvalue()


def test_written_line_contains_redacted_msg(buf):
    line = _log(buf)
    assert "pw is *** and ***" in line
    record = json.loads(line)
    assert record["msg"] == "pw is *** and ***"


def test_detail_field_is_redacted_and_short_secret_ignored(buf):
    line = _log(buf)
    record = json.loads(line)
    assert record["detail"] == "abc ***"


def test_redact_returns_redacted_text(buf):
    assert dmt_logging.redact("x hunter22 y") == "x *** y"


def test_ac_log_005_full_scenario(buf):
    line = _log(buf)
    assert "hunter22" not in line
    assert "-extended" not in line
    assert "pw is *** and ***" in line
    record = json.loads(line)
    assert record["detail"] == "abc ***"
    assert dmt_logging.redact("x hunter22 y") == "x *** y"