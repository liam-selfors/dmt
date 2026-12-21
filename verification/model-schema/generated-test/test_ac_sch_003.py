# hotdocs-criterion: sha256:7968e1da87fd8db27d3fb52d785c8bb02559570bd1c0f40e7d31d986e9d0c2dd
"""AC-SCH-003: validate reports type/domain exclusivity and empty columns.

Covers: R-SCH-003
"""

import model_schema


TYPE_OR_DOMAIN = "exactly one of type or domain is required"
EMPTY_COLUMNS = "columns must not be empty"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_document():
    return {
        "version": 1,
        "entities": [
            {
                "name": "first_entity",
                "columns": [
                    {"name": "a"},
                    {"name": "b", "type": "int", "domain": "d"},
                ],
            },
            {
                "name": "second_entity",
                "columns": [],
            },
        ],
    }


def issue_pairs(issues):
    return [(field(issue, "pointer"), field(issue, "message")) for issue in issues]


def test_validate_returns_a_list_of_issues():
    issues = model_schema.validate(build_document())
    assert isinstance(issues, list)
    assert issues, "an invalid document must produce at least one issue"


def test_column_with_neither_type_nor_domain_is_reported():
    pairs = issue_pairs(model_schema.validate(build_document()))
    assert ("/entities/0/columns/0", TYPE_OR_DOMAIN) in pairs, pairs


def test_column_with_both_type_and_domain_is_reported():
    pairs = issue_pairs(model_schema.validate(build_document()))
    assert ("/entities/0/columns/1", TYPE_OR_DOMAIN) in pairs, pairs


def test_entity_with_empty_columns_and_no_templates_is_reported():
    pairs = issue_pairs(model_schema.validate(build_document()))
    assert ("/entities/1/columns", EMPTY_COLUMNS) in pairs, pairs


def test_all_three_issues_are_reported_together():
    pairs = issue_pairs(model_schema.validate(build_document()))
    expected = [
        ("/entities/0/columns/0", TYPE_OR_DOMAIN),
        ("/entities/0/columns/1", TYPE_OR_DOMAIN),
        ("/entities/1/columns", EMPTY_COLUMNS),
    ]
    missing = [pair for pair in expected if pair not in pairs]
    assert not missing, "missing issues: " + repr(missing) + " in " + repr(pairs)