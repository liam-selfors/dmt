# hotdocs-criterion: sha256:70af94b4884d4612cce896cd624cc7cc6f753c7a411b8d6a8079a3b620f01c91
import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_004_level_filter_and_json_file_gets_every_event(tmp_path):
    buf = io.StringIO()
    log_path = tmp_path / "logs" / "dmt.log"
    assert not log_path.parent.exists()

    dmt_logging.configure(fmt="text", level="warn", stream=buf, log_path=str(log_path))

    dmt_logging.log("debug", "a", "one")
    dmt_logging.log("warn", "b", "two")

    # Stream: only the warn event, in text format.
    stream_lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    assert len(stream_lines) == 1, buf.getvalue()
    assert "two" in stream_lines[0]
    assert "one" not in buf.getvalue()

    # File: parent directories created; every event as one JSON line.
    assert log_path.is_file()
    file_lines = [
        ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    assert len(file_lines) == 2, file_lines
    records = [json.loads(ln) for ln in file_lines]
    assert all(isinstance(r, dict) for r in records)
    assert [r["event"] for r in records] == ["a", "b"]
    assert [r["msg"] for r in records] == ["one", "two"]
    assert [r["level"] for r in records] == ["debug", "warn"]
    for r in records:
        assert list(r.keys())[:5] == ["ts", "level", "event", "msg", "invocation_id"]