# hotdocs-criterion: sha256:6026e213969f7061b6149ba40d7a0070ce3711284f08463b86c43fdf85b4a72e
"""AC-SCH-003: columns need exactly one of type or domain; entity columns must not be empty."""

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
    return {(field(i, "pointer"), field(i, "message")) for i in issues}


def test_column_with_neither_type_nor_domain_is_reported():
    issues = model_schema.validate(_document())
    assert isinstance(issues, list)
    pairs = _pairs(issues)
    assert (
        "/entities/0/columns/0",
        "exactly one of type or domain is required",
    ) in pairs, pairs


def test_column_with_both_type_and_domain_is_reported():
    issues = model_schema.validate(_document())
    pairs = _pairs(issues)
    assert (
        "/entities/0/columns/1",
        "exactly one of type or domain is required",
    ) in pairs, pairs


def test_entity_with_empty_columns_and_no_templates_is_reported():
    issues = model_schema.validate(_document())
    pairs = _pairs(issues)
    assert (
        "/entities/1/columns",
        "columns must not be empty",
    ) in pairs, pairs


def test_all_three_issues_reported_together():
    issues = model_schema.validate(_document())
    pairs = _pairs(issues)
    expected = {
        ("/entities/0/columns/0", "exactly one of type or domain is required"),
        ("/entities/0/columns/1", "exactly one of type or domain is required"),
        ("/entities/1/columns", "columns must not be empty"),
    }
    assert expected <= pairs, pairs