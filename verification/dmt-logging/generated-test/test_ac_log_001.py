# hotdocs-criterion: sha256:d2547f0f2a3463abcbb954fe7a1fbf91711d83a76de169559395e01d63f7a6ac
import io
import json

import pytest

import dmt_logging


def _lines(stream):
    return [line for line in stream.getvalue().splitlines() if line.strip()]


def _is_json_object(line):
    try:
        value = json.loads(line)
    except ValueError:
        return False
    return isinstance(value, dict)


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_001_format_from_env_then_explicit_fmt_and_invalid_fmt(monkeypatch):
    monkeypatch.setenv("DMT_LOG_FORMAT", "json")

    # First call: no fmt, so the environment variable (json) decides.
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
    dmt_logging.log("info", "test.second", "second message", step=2)

    second_lines = _lines(second)
    assert len(second_lines) == 1, second.getvalue()
    assert not _is_json_object(second_lines[0]), second_lines[0]
    assert "second message" in second_lines[0]

    # The first stream received nothing more after reconfiguration.
    assert len(_lines(first)) == 1

    # An unsupported format is rejected.
    with pytest.raises(ValueError):
        dmt_logging.configure(fmt="xml")