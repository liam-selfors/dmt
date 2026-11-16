import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_log_005_registered_secrets_redacted_longest_first():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)
    dmt_logging.register_secret("abc")
    dmt_logging.register_secret("hunter22")
    dmt_logging.register_secret("hunter22-extended")

    dmt_logging.log(
        "info",
        "e",
        "pw is hunter22-extended and hunter22",
        detail="abc hunter22",
    )

    output = buf.getvalue()
    lines = [ln for ln in output.splitlines() if ln.strip()]
    assert len(lines) == 1, f"expected exactly one written line, got: {output!r}"
    line = lines[0]

    assert "hunter22" not in line
    assert "-extended" not in line
    assert "pw is *** and ***" in line

    record = json.loads(line)
    assert _field(record, "msg") == "pw is *** and ***"
    assert _field(record, "detail") == "abc ***"

    assert dmt_logging.redact("x hunter22 y") == "x *** y"