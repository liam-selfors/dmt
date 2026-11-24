# hotdocs-criterion: sha256:b5bcf9f300c1d234508d313a5711056aa48d085414d138f63bccd9dad24382c3
import io
import json

import dmt_logging


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_log_006_sensitive_field_names_redacted_at_any_depth():
    dmt_logging.reset()
    try:
        buf = io.StringIO()
        dmt_logging.configure(fmt="json", stream=buf)
        dmt_logging.log(
            "info",
            "e",
            "m",
            Password="p1",
            creds={"user": "u", "nested": {"token": "t1"}},
        )
        output = buf.getvalue()
        lines = [line for line in output.splitlines() if line.strip()]
        assert len(lines) == 1, output
        record = json.loads(lines[0])

        assert record["Password"] == "***"
        creds = record["creds"]
        assert isinstance(creds, dict)
        assert creds["user"] == "u"
        assert creds["nested"]["token"] == "***"

        assert "p1" not in output
        assert "t1" not in output
    finally:
        dmt_logging.reset()