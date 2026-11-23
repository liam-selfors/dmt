# hotdocs-criterion: sha256:a9cd7280509aefcb51ab752fc8af286b075601f600fe00ff995a72a9864a9212
import io
import json
import uuid

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging_state():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _records(buf):
    lines = [line for line in buf.getvalue().splitlines() if line.strip()]
    return [json.loads(line) for line in lines]


def _is_uuid4(text):
    try:
        parsed = uuid.UUID(text)
    except (ValueError, TypeError, AttributeError):
        return False
    return parsed.version == 4 and str(parsed) == text.lower()


def test_ac_log_007_invocation_id_stable_until_reset_and_on_every_record():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    dmt_logging.log("info", "test.first", "first message")
    dmt_logging.log("info", "test.second", "second message")

    id_before_reset = dmt_logging.invocation_id()

    first_records = _records(buf)
    assert len(first_records) == 2, first_records

    assert isinstance(id_before_reset, str)
    assert _is_uuid4(id_before_reset), id_before_reset

    for record in first_records:
        assert "invocation_id" in record, record
        assert record["invocation_id"] == id_before_reset, record

    assert first_records[0]["invocation_id"] == first_records[1]["invocation_id"]

    dmt_logging.reset()

    buf2 = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf2)
    dmt_logging.log("info", "test.third", "third message")

    after_records = _records(buf2)
    assert len(after_records) == 1, after_records
    after_id = after_records[0]["invocation_id"]

    assert isinstance(after_id, str)
    assert _is_uuid4(after_id), after_id
    assert after_id != id_before_reset

    # Nothing written after reset landed on the old stream.
    assert len(_records(buf)) == 2