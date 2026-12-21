# hotdocs-criterion: sha256:a931cde4357237485ee0a668c4ef9f1cd96cd386cc9207a2f4ddaf350b4b80ca
"""AC-LOG-006: sensitive field names are masked at any depth (covers R-LOG-006).

Given configure(fmt="json", stream=buf)
When log("info", "e", "m", Password="p1",
         creds={"user": "u", "nested": {"token": "t1"}}) is called
Then the line has Password "***", creds.user "u" and creds.nested.token "***"
"""

import io
import json

import pytest

import dmt_logging


@pytest.fixture(autouse=True)
def _reset_logging_state():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def _emit():
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)
    dmt_logging.log(
        "info",
        "e",
        "m",
        Password="p1",
        creds={"user": "u", "nested": {"token": "t1"}},
    )
    return buf.getvalue()


def _single_record(output):
    lines = [line for line in output.splitlines() if line.strip()]
    assert len(lines) == 1, "expected exactly one log line, got: " + repr(output)
    record = json.loads(lines[0])
    assert isinstance(record, dict)
    return record


def test_ac_log_006_sensitive_field_names_are_masked_at_any_depth():
    output = _emit()
    record = _single_record(output)

    # Top-level field whose name matches "password" case-insensitively.
    assert "Password" in record
    assert record["Password"] == "***"

    # Non-sensitive key inside a dict field value is left untouched.
    assert "creds" in record
    creds = record["creds"]
    assert isinstance(creds, dict)
    assert creds["user"] == "u"

    # Sensitive key nested deeper inside a dict field value is masked.
    nested = creds["nested"]
    assert isinstance(nested, dict)
    assert nested["token"] == "***"


def test_ac_log_006_original_secret_values_do_not_appear_in_the_line():
    output = _emit()
    record = _single_record(output)

    assert record["event"] == "e"
    assert record["msg"] == "m"
    assert record["level"] == "info"

    # The raw values of the masked fields must not leak anywhere in the line.
    assert "p1" not in output
    assert "t1" not in output