import io
import json
import uuid

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_state():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _records(buf):
    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    return [json.loads(ln) for ln in lines]


def _is_uuid4(value):
    assert isinstance(value, str)
    parsed = uuid.UUID(value)
    return parsed.version == 4 and str(parsed) == value.lower()


def test_invocation_id_stable_until_reset_and_carried_by_records():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    dmt_logging.log("info", "test.first", "first message")
    dmt_logging.log("info", "test.second", "second message")

    id_before = dmt_logging.invocation_id()

    dmt_logging.reset()

    buf2 = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf2)
    dmt_logging.log("info", "test.third", "third message")

    first = _records(buf)
    assert len(first) == 2
    assert first[0]["invocation_id"] == first[1]["invocation_id"]
    assert first[0]["invocation_id"] == id_before
    assert _is_uuid4(id_before)

    second = _records(buf2)
    assert len(second) == 1
    after_id = second[0]["invocation_id"]
    assert after_id != id_before
    assert _is_uuid4(after_id)
    assert after_id == dmt_logging.invocation_id()