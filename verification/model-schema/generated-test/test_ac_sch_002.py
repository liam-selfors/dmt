# hotdocs-criterion: sha256:d38b1adc877a14392028fefd3b9f9e9ff0eb4af924b8a7339c65d4bace9ff722
import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _document():
    return {
        "version": 1,
        "entities": [
            {
                "name": "c",
                "columns": [
                    {"name": "id", "type": "bigint", "nullable": "yes"}
                ],
                "colour": 1,
            }
        ],
    }


def test_ac_sch_002_reports_every_violation():
    issues = model_schema.validate(_document())
    assert isinstance(issues, list)
    assert len(issues) == 2, [
        (field(i, "pointer"), field(i, "message")) for i in issues
    ]

    by_pointer = {}
    for issue in issues:
        pointer = field(issue, "pointer")
        assert pointer not in by_pointer, "duplicate pointer " + repr(pointer)
        by_pointer[pointer] = field(issue, "message")

    assert set(by_pointer) == {
        "/entities/0/colour",
        "/entities/0/columns/0/nullable",
    }
    assert "unknown key colour" in by_pointer["/entities/0/colour"]
    assert "must be a boolean" in by_pointer["/entities/0/columns/0/nullable"]


def test_ac_sch_002_none_is_empty_file():
    issues = model_schema.validate(None)
    assert isinstance(issues, list)
    assert len(issues) == 1
    issue = issues[0]
    assert field(issue, "pointer") == ""
    assert "file is empty" in field(issue, "message")