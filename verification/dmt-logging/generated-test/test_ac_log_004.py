import io
import json
import os

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_004_level_filter_on_stream_but_file_gets_every_event_as_json(tmp_path):
    buf = io.StringIO()
    log_path = os.path.join(str(tmp_path), "logs", "dmt.log")
    assert not os.path.exists(os.path.dirname(log_path))

    dmt_logging.configure(fmt="text", level="warn", stream=buf, log_path=log_path)

    dmt_logging.log("debug", "a", "one")
    dmt_logging.log("warn", "b", "two")

    # Stream: only the warn event's line survives the level filter.
    out = buf.getvalue()
    stream_lines = [ln for ln in out.splitlines() if ln.strip()]
    assert len(stream_lines) == 1, f"expected exactly one stream line, got: {stream_lines!r}"
    assert "two" in stream_lines[0]

    # File: parent directories were created, and both events are present as JSON.
    assert os.path.isfile(log_path)
    with open(log_path, "r", encoding="utf-8") as fh:
        file_lines = [ln for ln in fh.read().splitlines() if ln.strip()]
    assert len(file_lines) == 2, f"expected two file lines, got: {file_lines!r}"

    records = [json.loads(ln) for ln in file_lines]
    for rec in records:
        assert isinstance(rec, dict)
    assert [rec["event"] for rec in records] == ["a", "b"]
    assert records[0]["level"] == "debug"
    assert records[0]["msg"] == "one"
    assert records[1]["level"] == "warn"
    assert records[1]["msg"] == "two"