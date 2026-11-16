import io
import json
from pathlib import Path

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_002_json_line_shape_and_order():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    dmt_logging.log("info", "compile.done", "compiled 3 nodes", nodes=3, path=Path("/x"))

    output = buf.getvalue()
    lines = [line for line in output.splitlines() if line.strip() != ""]
    assert len(lines) == 1, f"expected exactly one line, got {output!r}"
    assert len(output.splitlines()) == 1, f"expected exactly one line, got {output!r}"

    record = json.loads(lines[0])
    assert isinstance(record, dict)

    assert list(record.keys()) == [
        "ts",
        "level",
        "event",
        "msg",
        "invocation_id",
        "nodes",
        "path",
    ]

    assert record["level"] == "info"
    assert record["event"] == "compile.done"
    assert record["msg"] == "compiled 3 nodes"
    assert record["nodes"] == 3
    assert isinstance(record["nodes"], int) and not isinstance(record["nodes"], bool)
    assert record["path"] == "/x"
    assert record["invocation_id"] == dmt_logging.invocation_id()

    assert isinstance(record["ts"], str)
    assert record["ts"].endswith("Z")