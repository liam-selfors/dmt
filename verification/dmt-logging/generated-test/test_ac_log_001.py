# hotdocs-criterion: sha256:6ee3b3955a7e7f07bfef259ac535adcb746885c76e739787cd000db3d3b7a8cc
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
    return [line for line in buf.getvalue().splitlines() if line.strip()]


def _is_json_object(line):
    try:
        value = json.loads(line)
    except ValueError:
        return False
    return isinstance(value, dict)


def test_ac_log_001_env_json_then_explicit_text_and_invalid_fmt(monkeypatch):
    monkeypatch.setenv("DMT_LOG_FORMAT", "json")

    # First call: no fmt, so the environment variable (json) applies.
    first = io.StringIO()
    dmt_logging.configure(stream=first)
    dmt_logging.log("info", "test.first", "first message", step=1)

    first_lines = _lines(first)
    assert len(first_lines) == 1
    record = json.loads(first_lines[0])
    assert isinstance(record, dict)
    keys = list(record.keys())
    assert keys[:5] == ["ts", "level", "event", "msg", "invocation_id"]
    assert record["level"] == "info"
    assert record["event"] == "test.first"
    assert record["msg"] == "first message"
    assert record["step"] == 1
    assert isinstance(record["ts"], str) and record["ts"].endswith("Z")

    # Second call: explicit fmt="text" overrides the environment variable.
    second = io.StringIO()
    dmt_logging.configure(fmt="text", stream=second)
    dmt_logging.log("info", "test.second", "second message")

    second_lines = _lines(second)
    assert len(second_lines) == 1
    text_line = second_lines[0]
    assert not _is_json_object(text_line)
    assert "second message" in text_line

    # The first stream received nothing further after reconfiguration.
    assert len(_lines(first)) == 1

    # An unknown format is rejected.
    with pytest.raises(ValueError):
        dmt_logging.configure(fmt="xml")