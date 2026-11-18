# hotdocs-criterion: sha256:38842e468fcf2063823df808585cbc0da059a03502318913a5e339cdd60ccf17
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

    # Neither secret nor any leftover fragment of the longer secret survives.
    assert "hunter22" not in line
    assert "-extended" not in line
    assert "pw is *** and ***" in line

    record = json.loads(line)
    assert record["event"] == "e"
    assert record["msg"] == "pw is *** and ***"
    # "abc" is shorter than 4 characters and is therefore not a secret.
    assert record["detail"] == "abc ***"

    assert dmt_logging.redact("x hunter22 y") == "x *** y"