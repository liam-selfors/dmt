import io
import re

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_text_format_writes_one_line_per_event_with_level_prefix_for_error():
    buf = io.StringIO()
    dmt_logging.configure(fmt="text", stream=buf)

    dmt_logging.log("info", "e", "hello")
    dmt_logging.log("error", "e", "boom")

    content = buf.getvalue()
    lines = content.splitlines()
    assert len(lines) == 2, f"expected exactly two lines, got {lines!r}"
    assert re.match(r"^\d\d:\d\d:\d\d  hello$", lines[0]), lines[0]
    assert re.match(r"^\d\d:\d\d:\d\d  ERROR: boom$", lines[1]), lines[1]