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


def test_level_filter_on_stream_and_all_levels_json_to_file(tmp_path):
    buf = io.StringIO()
    log_path = tmp_path / "logs" / "dmt.log"
    assert not log_path.parent.exists()

    dmt_logging.configure(fmt="text", level="warn", stream=buf, log_path=str(log_path))

    dmt_logging.log("debug", "a", "one")
    dmt_logging.log("warn", "b", "two")

    # Stream: only the warn ("two") line survives the level filter.
    stream_lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    assert len(stream_lines) == 1, stream_lines
    assert "two" in stream_lines[0]
    assert "one" not in buf.getvalue()

    # File: parent dirs created, every event appended as JSON regardless of format/level.
    assert os.path.isfile(str(log_path))
    with open(str(log_path), "r", encoding="utf-8") as fh:
        file_lines = [ln for ln in fh.read().splitlines() if ln.strip()]
    assert len(file_lines) == 2, file_lines

    records = [json.loads(ln) for ln in file_lines]
    assert [r["event"] for r in records] == ["a", "b"]
    assert [r["msg"] for r in records] == ["one", "two"]
    assert [r["level"] for r in records] == ["debug", "warn"]
    for r in records:
        keys = list(r.keys())
        assert keys[:5] == ["ts", "level", "event", "msg", "invocation_id"]