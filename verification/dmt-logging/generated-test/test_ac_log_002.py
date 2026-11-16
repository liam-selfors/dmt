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
    lines = [ln for ln in output.splitlines() if ln.strip() != ""]
    assert len(lines) == 1, f"expected exactly one line, got {output!r}"
    # One line per event: the only newline (if any) is the terminating one.
    assert output.rstrip("\n").count("\n") == 0

    pairs = json.loads(lines[0], object_pairs_hook=lambda kv: kv)
    keys = [k for k, _ in pairs]
    assert keys == ["ts", "level", "event", "msg", "invocation_id", "nodes", "path"]

    record = dict(pairs)
    assert record["level"] == "info"
    assert record["event"] == "compile.done"
    assert record["msg"] == "compiled 3 nodes"
    assert record["nodes"] == 3
    assert isinstance(record["nodes"], int) and not isinstance(record["nodes"], bool)
    assert record["path"] == str(Path("/x"))
    assert record["path"] == "/x"
    assert isinstance(record["ts"], str)
    assert record["ts"].endswith("Z")
    assert isinstance(record["invocation_id"], str)
    assert record["invocation_id"] == dmt_logging.invocation_id()