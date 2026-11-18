# hotdocs-criterion: sha256:0e6f4444b36e216fd7d7cccf0e3137f741591ffc3871fd129142a9c228ccd6ff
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


def test_ac_log_002_json_line_shape_and_key_order():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    dmt_logging.log("info", "compile.done", "compiled 3 nodes", nodes=3, path=Path("/x"))

    output = buf.getvalue()
    lines = [line for line in output.splitlines() if line.strip() != ""]
    assert len(lines) == 1, "expected exactly one line, got: " + repr(output)
    assert output.endswith("\n") or output.count("\n") == 0
    assert output.rstrip("\n").count("\n") == 0, "record must be a single line: " + repr(output)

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
    assert record["path"] == "/x"

    assert isinstance(record["ts"], str)
    assert record["ts"].endswith("Z")

    assert isinstance(record["invocation_id"], str)
    assert record["invocation_id"] == dmt_logging.invocation_id()