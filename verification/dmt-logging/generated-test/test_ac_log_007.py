# hotdocs-criterion: sha256:2e5031b918ecc42223741a87ad3691bc69d5cf6bd6f446fabd195250c14e1c8e
import io
import json
import uuid

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _clean_state():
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
    assert value.lower() in (str(parsed), parsed.hex)


def test_ac_log_007_invocation_id_stable_until_reset():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    dmt_logging.log("info", "test.first", "first message", step=1)
    dmt_logging.log("info", "test.second", "second message", step=2)

    id_before_reset = dmt_logging.invocation_id()
    _assert_uuid4(id_before_reset)
    # Stable across repeated calls within the same invocation.
    assert dmt_logging.invocation_id() == id_before_reset

    first_records = _records(buf)
    assert len(first_records) == 2
    for record in first_records:
        assert "invocation_id" in record
        assert record["invocation_id"] == id_before_reset
        _assert_uuid4(record["invocation_id"])
    assert first_records[0]["invocation_id"] == first_records[1]["invocation_id"]

    dmt_logging.reset()

    buf2 = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf2)
    dmt_logging.log("info", "test.third", "third message", step=3)

    # Nothing further was written to the old stream.
    assert len(_records(buf)) == 2

    after_records = _records(buf2)
    assert len(after_records) == 1
    after_id = after_records[0]["invocation_id"]
    _assert_uuid4(after_id)
    assert after_id != id_before_reset
    assert after_id == dmt_logging.invocation_id()