# hotdocs-criterion: sha256:e67c334d885c84a59efc4142691f97eb0afebc93a48a3dfa3d4aa910c7c8b1a1
import io
import json
import uuid

import pytest

import dmt_logging


def _records(buf):
    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    return [json.loads(ln) for ln in lines]


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_invocation_id_stable_until_reset_and_carried_by_every_record():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    dmt_logging.log("info", "test.first", "first message")
    dmt_logging.log("info", "test.second", "second message")

    id_before = dmt_logging.invocation_id()
    assert isinstance(id_before, str)

    parsed = uuid.UUID(id_before)
    assert parsed.version == 4
    assert str(parsed) == id_before.lower()

    # Stable across calls within the same invocation.
    assert dmt_logging.invocation_id() == id_before

    first_records = _records(buf)
    assert len(first_records) == 2
    for rec in first_records:
        assert "invocation_id" in rec
        assert rec["invocation_id"] == id_before
    assert first_records[0]["invocation_id"] == first_records[1]["invocation_id"]

    dmt_logging.reset()

    buf2 = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf2)
    dmt_logging.log("info", "test.third", "third message")

    after_records = _records(buf2)
    assert len(after_records) == 1
    after_id = after_records[0]["invocation_id"]
    assert isinstance(after_id, str)
    assert after_id != id_before

    parsed_after = uuid.UUID(after_id)
    assert parsed_after.version == 4

    assert dmt_logging.invocation_id() == after_id

    # Nothing from after reset leaked into the first stream.
    assert len(_records(buf)) == 2