# hotdocs-criterion: sha256:ea9644231ee728e3266cd86187c4845b054b5311ad51e9025e62c291b7df1113
"""AC-SCH-002: validate reports every schema violation, and None is an empty file."""

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def pairs(issues):
    return sorted((field(issue, "pointer"), field(issue, "message")) for issue in issues)


def make_document():
    return {
        "version": 1,
        "entities": [
            {
                "name": "c",
                "columns": [{"name": "id", "type": "bigint", "nullable": "yes"}],
                "colour": 1,
            }
        ],
    }


def test_document_with_two_violations_returns_exactly_two_issues():
    issues = model_schema.validate(make_document())

    assert isinstance(issues, list)
    assert len(issues) == 2, pairs(issues)
    assert pairs(issues) == [
        ("/entities/0/colour", "unknown key colour"),
        ("/entities/0/columns/0/nullable", "must be a boolean"),
    ]


def test_none_returns_one_file_is_empty_issue():
    issues = model_schema.validate(None)

    assert isinstance(issues, list)
    assert len(issues) == 1, pairs(issues)
    assert field(issues[0], "pointer") == ""
    assert field(issues[0], "message") == "file is empty"


def test_validate_on_each_in_sequence():
    first = model_schema.validate(make_document())
    second = model_schema.validate(None)

    assert pairs(first) == [
        ("/entities/0/colour", "unknown key colour"),
        ("/entities/0/columns/0/nullable", "must be a boolean"),
    ]
    assert pairs(second) == [("", "file is empty")]