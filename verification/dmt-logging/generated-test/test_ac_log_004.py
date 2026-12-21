# hotdocs-criterion: sha256:57c26793d470e4cea83800ef3a43cc71e0b38d360d3f21bfaebeae4cd1b27f2e
import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_004_stream_filters_by_level_and_file_gets_every_event_as_json(tmp_path):
    buf = io.StringIO()
    log_path = tmp_path / "logs" / "dmt.log"
    assert not log_path.parent.exists()

    dmt_logging.configure(fmt="text", level="warn", stream=buf, log_path=str(log_path))
    dmt_logging.log("debug", "a", "one")
    dmt_logging.log("warn", "b", "two")

    # The stream holds only the "two" line: the debug event is below "warn".
    stream_lines = [line for line in buf.getvalue().splitlines() if line.strip()]
    assert len(stream_lines) == 1, stream_lines
    assert "two" in stream_lines[0]
    assert "one" not in buf.getvalue()

    # The file exists (parent directories created) and holds both events as JSON lines.
    assert log_path.is_file()
    file_lines = [
        line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    assert len(file_lines) == 2, file_lines

    records = [json.loads(line) for line in file_lines]
    assert all(isinstance(record, dict) for record in records)
    assert [record["event"] for record in records] == ["a", "b"]
    assert [record["level"] for record in records] == ["debug", "warn"]
    assert [record["msg"] for record in records] == ["one", "two"]