# hotdocs-criterion: sha256:939a3fc4218367d2f31d387e1c1ec9866bdb80796c37f10396b4ea0509f46e98
"""AC-LOG-003 (covers R-LOG-003): text format writes one line per event.

Given configure(fmt="text", stream=buf)
When log("info", "e", "hello") and log("error", "e", "boom") are called
Then buf holds two lines matching "^\\d\\d:\\d\\d:\\d\\d  hello$" and
     "^\\d\\d:\\d\\d:\\d\\d  ERROR: boom$"
"""

import io
import re

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _clean_logging_state():
    dmt_logging.reset()
    try:
        yield
    finally:
        dmt_logging.reset()


def test_ac_log_003_text_format_writes_one_line_per_event():
    buf = io.StringIO()
    dmt_logging.configure(fmt="text", stream=buf)

    dmt_logging.log("info", "e", "hello")
    dmt_logging.log("error", "e", "boom")

    lines = buf.getvalue().splitlines()

    assert len(lines) == 2, "expected exactly two lines, got: " + repr(lines)
    assert re.match(r"^\d\d:\d\d:\d\d  hello$", lines[0]), repr(lines[0])
    assert re.match(r"^\d\d:\d\d:\d\d  ERROR: boom$", lines[1]), repr(lines[1])