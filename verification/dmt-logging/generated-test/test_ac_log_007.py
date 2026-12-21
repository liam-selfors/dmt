# hotdocs-criterion: sha256:53e3a18c895bedf36ec0606b1fb6bd5c2e88c5bf0468f0517731017122c9dc16
"""Acceptance test for AC-LOG-007 (covers R-LOG-007) of comp-dmt-logging.

Given configure(fmt="json", stream=buf)
When log is called twice, then reset() is called,
  configure(fmt="json", stream=buf2) and log called again
Then both first records carry the same invocation_id equal to
  invocation_id() before reset, it is a valid UUID4, and the record after
  reset carries a different one
"""

import io
import json
import uuid

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _clean_logging_state():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _records(buf):
    lines = [line for line in buf.getvalue().splitlines() if line.strip()]
    return [json.loads(line) for line in lines]


def _assert_uuid4(value):
    assert isinstance(value, str)
    parsed = uuid.UUID(value)
    assert parsed.version == 4
    assert str(parsed) == value.lower()


def test_ac_log_007_invocation_id_stable_until_reset():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    dmt_logging.log("info", "apply.step.start", "first message")
    dmt_logging.log("info", "apply.step.done", "second message")

    before_reset = dmt_logging.invocation_id()

    first_records = _records(buf)
    assert len(first_records) == 2
    first, second = first_records

    assert "invocation_id" in first
    assert "invocation_id" in second
    assert first["invocation_id"] == second["invocation_id"]
    assert first["invocation_id"] == before_reset

    # invocation_id() is stable for the life of the process until reset().
    assert dmt_logging.invocation_id() == before_reset

    _assert_uuid4(before_reset)

    dmt_logging.reset()

    buf2 = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf2)
    dmt_logging.log("info", "apply.step.start", "third message")

    after_records = _records(buf2)
    assert len(after_records) == 1
    third = after_records[0]

    assert "invocation_id" in third
    assert third["invocation_id"] != before_reset
    assert third["invocation_id"] == dmt_logging.invocation_id()
    _assert_uuid4(third["invocation_id"])

    # Nothing written after reset leaked into the first stream.
    assert len(_records(buf)) == 2