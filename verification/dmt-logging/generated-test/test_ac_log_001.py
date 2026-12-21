# hotdocs-criterion: sha256:45e4f1f2f05cf8e9e8fadd262f274c20040b333e148b0d679287a23fb0d63572
"""Acceptance test for AC-LOG-001 (covers R-LOG-001) of comp-dmt-logging."""

import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _clean_logging_state():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _lines(stream):
    return [line for line in stream.getvalue().splitlines() if line.strip()]


def _is_json_object(line):
    try:
        value = json.loads(line)
    except ValueError:
        return False
    return isinstance(value, dict)


def test_env_json_then_explicit_text_then_invalid_fmt(monkeypatch):
    monkeypatch.setenv("DMT_LOG_FORMAT", "json")

    # First call: no fmt, so the environment variable selects json.
    json_stream = io.StringIO()
    dmt_logging.configure(stream=json_stream)
    dmt_logging.log("info", "test.event.json", "hello json", step=1)

    json_lines = _lines(json_stream)
    assert len(json_lines) == 1, json_stream.getvalue()
    record = json.loads(json_lines[0])
    assert isinstance(record, dict)
    assert record["level"] == "info"
    assert record["event"] == "test.event.json"
    assert record["msg"] == "hello json"
    assert record["step"] == 1
    assert "ts" in record
    assert "invocation_id" in record

    # Second call: explicit fmt="text" overrides the environment variable.
    text_stream = io.StringIO()
    dmt_logging.configure(fmt="text", stream=text_stream)
    dmt_logging.log("info", "test.event.text", "hello text")

    text_lines = _lines(text_stream)
    assert len(text_lines) >= 1, "no text output was written"
    assert "hello text" in text_stream.getvalue()
    for line in text_lines:
        assert not _is_json_object(line), "expected a text line, got JSON: " + repr(line)

    # Nothing from the second log call went to the first stream.
    assert "hello text" not in json_stream.getvalue()

    # An unknown fmt is rejected.
    with pytest.raises(ValueError):
        dmt_logging.configure(fmt="xml")