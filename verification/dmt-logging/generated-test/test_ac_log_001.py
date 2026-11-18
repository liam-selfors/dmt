# hotdocs-criterion: sha256:f82af02293f983e9849b7c62a95224d37ce48d6509368435eff1e9e8f81bc08b
import io
import json

import pytest

import dmt_logging


def _lines(buf):
    return [ln for ln in buf.getvalue().splitlines() if ln.strip()]


def _is_json_object(line):
    try:
        value = json.loads(line)
    except (ValueError, TypeError):
        return False
    return isinstance(value, dict)


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_001_format_from_env_then_explicit_fmt_and_invalid_fmt(monkeypatch):
    monkeypatch.setenv("DMT_LOG_FORMAT", "json")

    # First call: no fmt -> format comes from DMT_LOG_FORMAT ("json")
    json_buf = io.StringIO()
    dmt_logging.configure(stream=json_buf)
    dmt_logging.log("info", "test.event.one", "first message", step=1)

    json_lines = _lines(json_buf)
    assert len(json_lines) >= 1, "expected at least one log line after first configure"
    for line in json_lines:
        assert _is_json_object(line), "expected JSON line, got: " + repr(line)
    record = json.loads(json_lines[-1])
    assert record["level"] == "info"
    assert record["event"] == "test.event.one"
    assert record["msg"] == "first message"
    assert record["step"] == 1
    keys = list(record.keys())
    assert keys[:5] == ["ts", "level", "event", "msg", "invocation_id"]

    # Second call: explicit fmt="text" overrides the environment variable
    text_buf = io.StringIO()
    dmt_logging.configure(fmt="text", stream=text_buf)
    dmt_logging.log("info", "test.event.two", "second message", step=2)

    text_lines = _lines(text_buf)
    assert len(text_lines) >= 1, "expected at least one log line after second configure"
    for line in text_lines:
        assert not _is_json_object(line), "expected text line, got JSON: " + repr(line)
    assert "second message" in text_buf.getvalue()

    # Nothing further was written to the JSON stream after reconfiguring
    assert len(_lines(json_buf)) == len(json_lines)

    # Invalid fmt raises ValueError
    with pytest.raises(ValueError):
        dmt_logging.configure(fmt="xml")