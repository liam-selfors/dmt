# hotdocs-criterion: sha256:0e5b506a481ac5ff230fcce8ab0c0dfb89b6877cb72f7ed1bdf9b1b4c3d458e7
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

    p = Path("/x")
    dmt_logging.log("info", "compile.done", "compiled 3 nodes", nodes=3, path=p)

    text = buf.getvalue()
    lines = [line for line in text.splitlines() if line.strip() != ""]
    assert len(lines) == 1, "expected exactly one line, got: " + repr(text)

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
    assert record["path"] == str(p)
    assert record["path"] == "/x"

    assert isinstance(record["ts"], str)
    assert record["ts"].endswith("Z")

    assert isinstance(record["invocation_id"], str)
    assert record["invocation_id"] == dmt_logging.invocation_id()