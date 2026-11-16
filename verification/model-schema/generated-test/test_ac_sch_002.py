import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _pairs(issues):
    return [(field(i, "pointer"), field(i, "message")) for i in issues]


def test_reports_every_violation_with_pointer_and_message():
    data = {
        "version": 1,
        "entities": [
            {
                "name": "c",
                "columns": [{"name": "id", "type": "bigint", "nullable": "yes"}],
                "colour": 1,
            }
        ],
    }
    issues = model_schema.validate(data)
    assert isinstance(issues, list)
    pairs = _pairs(issues)
    assert len(pairs) == 2, pairs
    assert sorted(pairs) == sorted(
        [
            ("/entities/0/colour", "unknown key colour"),
            ("/entities/0/columns/0/nullable", "must be a boolean"),
        ]
    ), pairs


def test_none_yields_single_file_is_empty_issue():
    issues = model_schema.validate(None)
    assert isinstance(issues, list)
    pairs = _pairs(issues)
    assert pairs == [("", "file is empty")], pairs