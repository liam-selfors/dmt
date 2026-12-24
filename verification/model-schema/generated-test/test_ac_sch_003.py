# hotdocs-criterion: sha256:344e96171be276aa9028aa23e55fac37c2ff55510abfb5ba576dd589a168dcf2
"""AC-SCH-003: validate reports columns with both or neither of type/domain,
and entities with an empty columns list and no templates (R-SCH-003)."""

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _document():
    return {
        "version": 1,
        "entities": [
            {
                "name": "first",
                "columns": [
                    {"name": "a"},
                    {"name": "b", "type": "int", "domain": "d"},
                ],
            },
            {
                "name": "second",
                "columns": [],
            },
        ],
    }


def _pairs(issues):
    return [(field(issue, "pointer"), field(issue, "message")) for issue in issues]


def test_ac_sch_003_type_domain_and_empty_columns_reported():
    issues = model_schema.validate(_document())

    assert isinstance(issues, list)
    pairs = _pairs(issues)

    assert (
        "/entities/0/columns/0",
        "exactly one of type or domain is required",
    ) in pairs, pairs
    assert (
        "/entities/0/columns/1",
        "exactly one of type or domain is required",
    ) in pairs, pairs
    assert (
        "/entities/1/columns",
        "columns must not be empty",
    ) in pairs, pairs


def test_ac_sch_003_issues_are_schema_issues_with_string_fields():
    issues = model_schema.validate(_document())
    assert issues, "expected at least one issue"
    for issue in issues:
        assert isinstance(field(issue, "pointer"), str)
        assert isinstance(field(issue, "message"), str)