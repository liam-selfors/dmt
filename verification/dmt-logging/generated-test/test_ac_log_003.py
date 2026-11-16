import io
import re
from datetime import datetime, timezone

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_text_format_writes_one_line_per_event_with_utc_time_and_level_prefix():
    buf = io.StringIO()
    dmt_logging.configure(fmt="text", stream=buf)

    before = datetime.now(timezone.utc).replace(microsecond=0)
    dmt_logging.log("info", "e", "hello")
    dmt_logging.log("error", "e", "boom")
    after = datetime.now(timezone.utc).replace(microsecond=0)

    content = buf.getvalue()
    lines = content.splitlines()
    assert len(lines) == 2, f"expected exactly two lines, got {lines!r}"

    assert re.match(r"^\d\d:\d\d:\d\d  hello$", lines[0]), lines[0]
    assert re.match(r"^\d\d:\d\d:\d\d  ERROR: boom$", lines[1]), lines[1]

    # Timestamps are UTC HH:MM:SS; check they fall in the observed window
    # (allowing for a midnight rollover by comparing against both bounds).
    allowed = {
        before.strftime("%H:%M:%S"),
        after.strftime("%H:%M:%S"),
    }
    # Include every second between before and after.
    t = before
    from datetime import timedelta
    while t <= after:
        allowed.add(t.strftime("%H:%M:%S"))
        t += timedelta(seconds=1)
    for line in lines:
        assert line[:8] in allowed, (line, sorted(allowed))