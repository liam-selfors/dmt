# hotdocs-criterion: sha256:2e724cad35fccd1d2ed03fcf6ac87c65f2e260601191a31517fde307207a0b37
import io
import re

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging_state():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_003_text_format_writes_one_line_per_event():
    buf = io.StringIO()
    dmt_logging.configure(fmt="text", stream=buf)

    dmt_logging.log("info", "e", "hello")
    dmt_logging.log("error", "e", "boom")

    lines = buf.getvalue().splitlines()
    assert len(lines) == 2, "expected exactly two lines, got: " + repr(buf.getvalue())

    assert re.match(r"^\d\d:\d\d:\d\d  hello$", lines[0]), repr(lines[0])
    assert re.match(r"^\d\d:\d\d:\d\d  ERROR: boom$", lines[1]), repr(lines[1])