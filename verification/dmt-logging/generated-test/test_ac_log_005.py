# hotdocs-criterion: sha256:4caff40c6f70392bdebf4713614732bb815bdc1a483b98ca717289b8cd4570d6
import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_005_secrets_redacted_longest_first():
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
    lines = [line for line in output.splitlines() if line.strip()]
    assert len(lines) == 1, "expected exactly one written line, got: " + repr(output)
    line = lines[0]

    assert "hunter22" not in line
    assert "-extended" not in line
    assert "pw is *** and ***" in line

    record = json.loads(line)
    assert record["msg"] == "pw is *** and ***"
    assert record["detail"] == "abc ***"

    assert dmt_logging.redact("x hunter22 y") == "x *** y"