# hotdocs-criterion: sha256:f24647cade7975a7e91f3da9c8f7ff14c7a499fd72e6f87398aaab2c1341b5dc
"""Generated test for AC-LOG-002 (covers R-LOG-002) of comp-dmt-logging.

Given configure(fmt="json", stream=buf)
When log("info", "compile.done", "compiled 3 nodes", nodes=3, path=Path("/x")) is called
Then buf holds one line that parses as JSON with keys in the order ts, level, event, msg,
  invocation_id, nodes, path, with nodes 3 and path "/x", and ts ending in "Z"
"""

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


def test_ac_log_002_json_line_shape():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    path_value = Path("/x")
    dmt_logging.log(
        "info", "compile.done", "compiled 3 nodes", nodes=3, path=path_value
    )

    content = buf.getvalue()
    lines = [line for line in content.splitlines() if line.strip()]
    assert len(lines) == 1, "expected exactly one line, got: " + repr(content)
    assert content.endswith("\n"), "the line must be newline-terminated: " + repr(
        content
    )
    assert content.count("\n") == 1, "expected exactly one line, got: " + repr(content)

    pairs = json.loads(lines[0], object_pairs_hook=list)
    assert isinstance(pairs, list), "the line must be a JSON object: " + repr(lines[0])

    keys = [key for key, _ in pairs]
    assert keys == [
        "ts",
        "level",
        "event",
        "msg",
        "invocation_id",
        "nodes",
        "path",
    ]

    record = dict(pairs)

    assert record["nodes"] == 3
    assert isinstance(record["nodes"], int)
    assert not isinstance(record["nodes"], bool)

    # A non-JSON-serializable field value is written as its str().
    assert record["path"] == str(path_value)
    assert record["path"].replace("\\", "/") == "/x"

    assert isinstance(record["ts"], str)
    assert record["ts"].endswith("Z")

    assert record["level"] == "info"
    assert record["event"] == "compile.done"
    assert record["msg"] == "compiled 3 nodes"
    assert record["invocation_id"] == dmt_logging.invocation_id()