# hotdocs-criterion: sha256:ad025853cf52c0c350bfd8f16be5b835962ff237369b872809db788039b70bab
import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _written_lines(buf):
    return [line for line in buf.getvalue().splitlines() if line.strip()]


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

    lines = _written_lines(buf)
    assert len(lines) == 1, lines
    line = lines[0]

    assert "hunter22" not in line
    assert "-extended" not in line
    assert "pw is *** and ***" in line

    record = json.loads(line)
    assert record["msg"] == "pw is *** and ***"
    assert record["detail"] == "abc ***"

    assert dmt_logging.redact("x hunter22 y") == "x *** y"