# hotdocs-criterion: sha256:8418ba5a89c7901310e5ab235b151c9818c7579c3531fe5ba730b6ba07d64252
import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_004_level_filter_and_json_file_sink(tmp_path):
    buf = io.StringIO()
    log_path = tmp_path / "logs" / "dmt.log"
    assert not log_path.parent.exists()

    dmt_logging.configure(fmt="text", level="warn", stream=buf, log_path=str(log_path))

    dmt_logging.log("debug", "a", "one")
    dmt_logging.log("warn", "b", "two")

    # The stream holds only the "two" line.
    stream_lines = [line for line in buf.getvalue().splitlines() if line.strip()]
    assert len(stream_lines) == 1, stream_lines
    assert "two" in stream_lines[0]
    assert "one" not in buf.getvalue()

    # The file was created (with parent directories) and holds two JSON lines.
    assert log_path.is_file()
    file_lines = [
        line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    assert len(file_lines) == 2, file_lines
    records = [json.loads(line) for line in file_lines]
    assert all(isinstance(r, dict) for r in records)
    assert [r["event"] for r in records] == ["a", "b"]
    assert records[0]["msg"] == "one"
    assert records[0]["level"] == "debug"
    assert records[1]["msg"] == "two"
    assert records[1]["level"] == "warn"