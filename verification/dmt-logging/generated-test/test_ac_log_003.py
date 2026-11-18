# hotdocs-criterion: sha256:2a74f8be5fb7576b08b9f2869b373501557a3cf5f54a3f790d0ec7a6a37a118e
import io
import re

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_ac_log_003_text_format_lines():
    buf = io.StringIO()
    dmt_logging.configure(fmt="text", stream=buf)

    dmt_logging.log("info", "e", "hello")
    dmt_logging.log("error", "e", "boom")

    output = buf.getvalue()
    lines = output.splitlines()
    assert len(lines) == 2, "expected exactly two lines, got: " + repr(output)

    assert re.match(r"^\d\d:\d\d:\d\d  hello$", lines[0]), repr(lines[0])
    assert re.match(r"^\d\d:\d\d:\d\d  ERROR: boom$", lines[1]), repr(lines[1])


def test_ac_log_003_text_format_omits_fields():
    buf = io.StringIO()
    dmt_logging.configure(fmt="text", stream=buf)

    dmt_logging.log("info", "e", "hello", step=3, extra="xyz")

    lines = buf.getvalue().splitlines()
    assert len(lines) == 1, repr(buf.getvalue())
    assert re.match(r"^\d\d:\d\d:\d\d  hello$", lines[0]), repr(lines[0])
    assert "xyz" not in lines[0]