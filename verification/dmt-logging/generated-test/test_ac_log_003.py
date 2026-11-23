# hotdocs-criterion: sha256:6127db19b8b3a6b56d8bc115eb938d6750bf16543fd15304c1b49e9f32fcf077
import io
import re

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_003_text_format_writes_one_line_per_event():
    buf = io.StringIO()
    dmt_logging.configure(fmt="text", stream=buf)

    dmt_logging.log("info", "e", "hello")
    dmt_logging.log("error", "e", "boom")

    output = buf.getvalue()
    lines = output.splitlines()
    assert len(lines) == 2, "expected exactly two lines, got: " + repr(output)

    assert re.match(r"^\d\d:\d\d:\d\d  hello$", lines[0]), repr(lines[0])
    assert re.match(r"^\d\d:\d\d:\d\d  ERROR: boom$", lines[1]), repr(lines[1])