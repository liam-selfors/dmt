import io
import json

import pytest

import dmt_logging


def _lines(stream):
    return [ln for ln in stream.getvalue().splitlines() if ln.strip()]


def _is_json_object(line):
    try:
        obj = json.loads(line)
    except (ValueError, TypeError):
        return False
    return isinstance(obj, dict)


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_001_format_precedence_and_invalid_fmt(monkeypatch):
    monkeypatch.setenv("DMT_LOG_FORMAT", "json")

    # First call: no fmt -> environment variable selects json.
    first = io.StringIO()
    dmt_logging.configure(stream=first)
    dmt_logging.log("info", "test.first", "first message", step=1)

    first_lines = _lines(first)
    assert len(first_lines) == 1, first.getvalue()
    record = json.loads(first_lines[0])
    assert isinstance(record, dict)
    keys = list(record.keys())
    assert keys[:5] == ["ts", "level", "event", "msg", "invocation_id"]
    assert record["level"] == "info"
    assert record["event"] == "test.first"
    assert record["msg"] == "first message"
    assert record["step"] == 1

    # Second call: explicit fmt="text" overrides the environment variable.
    second = io.StringIO()
    dmt_logging.configure(fmt="text", stream=second)
    dmt_logging.log("info", "test.second", "second message")

    second_lines = _lines(second)
    assert len(second_lines) >= 1, second.getvalue()
    for line in second_lines:
        assert not _is_json_object(line), line
    assert "second message" in second.getvalue()

    # The first stream received nothing further after reconfiguration.
    assert _lines(first) == first_lines

    # Invalid format raises ValueError.
    with pytest.raises(ValueError):
        dmt_logging.configure(fmt="xml", stream=io.StringIO())