import io
import json
import uuid

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _records(buf):
    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    return [json.loads(ln) for ln in lines]


def _is_uuid4(text):
    try:
        u = uuid.UUID(text)
    except (ValueError, TypeError, AttributeError):
        return False
    return u.version == 4 and str(u) == text.lower()


def test_invocation_id_stable_until_reset_and_carried_by_records():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    dmt_logging.log("info", "test.first", "first message", step=1)
    dmt_logging.log("info", "test.second", "second message", step=2)

    before_id = dmt_logging.invocation_id()
    assert isinstance(before_id, str)
    assert _is_uuid4(before_id), f"not a valid UUID4: {before_id!r}"

    first_records = _records(buf)
    assert len(first_records) == 2
    assert first_records[0]["invocation_id"] == before_id
    assert first_records[1]["invocation_id"] == before_id
    assert dmt_logging.invocation_id() == before_id

    dmt_logging.reset()

    buf2 = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf2)
    dmt_logging.log("info", "test.third", "third message", step=3)

    after_records = _records(buf2)
    assert len(after_records) == 1
    after_id = after_records[0]["invocation_id"]
    assert isinstance(after_id, str)
    assert _is_uuid4(after_id), f"not a valid UUID4: {after_id!r}"
    assert after_id != before_id
    assert after_id == dmt_logging.invocation_id()

    # nothing after reset leaked into the first stream
    assert len(_records(buf)) == 2