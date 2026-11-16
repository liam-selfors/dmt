import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _json_lines(buf):
    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    return [json.loads(ln) for ln in lines]


def test_ac_log_006_sensitive_field_names_redacted_at_any_depth():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    dmt_logging.log(
        "info",
        "e",
        "m",
        Password="p1",
        creds={"user": "u", "nested": {"token": "t1"}},
    )

    records = _json_lines(buf)
    assert len(records) == 1
    rec = records[0]

    assert rec["event"] == "e"
    assert rec["msg"] == "m"

    assert rec["Password"] == "***"
    assert isinstance(rec["creds"], dict)
    assert rec["creds"]["user"] == "u"
    assert rec["creds"]["nested"]["token"] == "***"

    raw = buf.getvalue()
    assert "p1" not in raw
    assert "t1" not in raw