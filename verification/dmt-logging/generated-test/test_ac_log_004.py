# hotdocs-criterion: sha256:aed6854add560e5274b472c40968822590bd01696a7c300074c2f421a0103c0f
import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    try:
        yield
    finally:
        dmt_logging.reset()


def test_ac_log_004_level_filter_on_stream_and_all_levels_to_json_file(tmp_path):
    buf = io.StringIO()
    log_path = tmp_path / "logs" / "dmt.log"
    assert not log_path.parent.exists()

    dmt_logging.configure(fmt="text", level="warn", stream=buf, log_path=str(log_path))

    dmt_logging.log("debug", "a", "one")
    dmt_logging.log("warn", "b", "two")

    stream_text = buf.getvalue()

    # Restore the unconfigured state so any open file handle is flushed/closed
    # before the file is read.
    dmt_logging.reset()

    # The stream holds only the "two" line.
    stream_lines = [line for line in stream_text.splitlines() if line.strip()]
    assert len(stream_lines) == 1, stream_text
    assert "two" in stream_lines[0]
    assert "one" not in stream_text

    # The file was created (with its parent directories) and holds two JSON lines.
    assert log_path.is_file()
    file_text = log_path.read_text(encoding="utf-8")
    file_lines = [line for line in file_text.splitlines() if line.strip()]
    assert len(file_lines) == 2, file_text

    records = [json.loads(line) for line in file_lines]
    for record in records:
        assert isinstance(record, dict)

    assert [r["event"] for r in records] == ["a", "b"]
    assert records[0]["level"] == "debug"
    assert records[0]["msg"] == "one"
    assert records[1]["level"] == "warn"
    assert records[1]["msg"] == "two"

    for record in records:
        keys = list(record.keys())
        assert keys[:5] == ["ts", "level", "event", "msg", "invocation_id"]