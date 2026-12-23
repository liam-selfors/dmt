# hotdocs-criterion: sha256:e2d117eb85782cd6b3869266aa2e0a69204baf96be9a50b8f61603a353f6edec
"""AC-SCH-002: validate reports every schema violation, and None is "file is empty"."""

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _pairs(issues):
    return [(field(issue, "pointer"), field(issue, "message")) for issue in issues]


def test_ac_sch_002_reports_every_violation():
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


def test_ac_sch_002_none_is_file_is_empty():
    issues = model_schema.validate(None)

    assert isinstance(issues, list)
    pairs = _pairs(issues)
    assert pairs == [("", "file is empty")], pairs