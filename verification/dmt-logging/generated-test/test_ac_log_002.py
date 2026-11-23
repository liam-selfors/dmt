# hotdocs-criterion: sha256:471a3cb58854466c03641dc80e69ff79a21cadb48f405414b1335cdd1ee053e1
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

    pairs = json.loads(lines[0], object_pairs_hook=lambda kv: kv)
    assert isinstance(pairs, list)
    keys = [k for k, _ in pairs]
    assert keys == ["ts", "level", "event", "msg", "invocation_id", "nodes", "path"]

    record = dict(pairs)
    assert record["nodes"] == 3
    assert record["path"] == "/x"
    assert isinstance(record["ts"], str)
    assert record["ts"].endswith("Z")
    assert record["level"] == "info"
    assert record["event"] == "compile.done"
    assert record["msg"] == "compiled 3 nodes"
    assert record["invocation_id"] == dmt_logging.invocation_id()