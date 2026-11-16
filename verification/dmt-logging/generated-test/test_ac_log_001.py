import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _lines(buf):
    return [ln for ln in buf.getvalue().splitlines() if ln.strip()]


def _is_json_object(line):
    try:
        value = json.loads(line)
    except ValueError:
        return False
    return isinstance(value, dict)


def test_ac_log_001_format_from_env_then_argument_and_invalid_rejected(monkeypatch):
    monkeypatch.setenv("DMT_LOG_FORMAT", "json")

    # First call: no fmt -> env var "json" read at configure time.
    buf_json = io.StringIO()
    dmt_logging.configure(stream=buf_json)
    dmt_logging.log("info", "test.first", "first message", step=1)

    json_lines = _lines(buf_json)
    assert len(json_lines) == 1, json_lines
    record = json.loads(json_lines[0])
    assert isinstance(record, dict)
    keys = list(record.keys())
    assert keys[:5] == ["ts", "level", "event", "msg", "invocation_id"]
    assert record["level"] == "info"
    assert record["event"] == "test.first"
    assert record["msg"] == "first message"
    assert record["step"] == 1

    # Second call: explicit fmt="text" overrides the environment.
    buf_text = io.StringIO()
    dmt_logging.configure(fmt="text", stream=buf_text)
    dmt_logging.log("info", "test.second", "second message", step=2)

    text_lines = _lines(buf_text)
    assert len(text_lines) == 1, text_lines
    line = text_lines[0]
    assert not _is_json_object(line), line
    assert "second message" in line
    # Nothing further was written to the first (json) stream.
    assert len(_lines(buf_json)) == 1

    # Invalid fmt raises ValueError.
    with pytest.raises(ValueError):
        dmt_logging.configure(fmt="xml", stream=io.StringIO())