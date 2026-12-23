# hotdocs-criterion: sha256:7467ccbf170f6a87170b51bd7fe1498202ca69d869e6b77de6f9a17ff8fb383a
"""AC-SCH-005: accepted_values items on a column or a domain must be scalars.

Covers: R-SCH-001
"""

import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


BASE_DOCUMENT = {
    "version": 1,
    "entities": [
        {
            "name": "c",
            "columns": [
                {
                    "name": "s",
                    "type": "string",
                    "accepted_values": ["a", 1, 2.5, True, None],
                }
            ],
        }
    ],
    "domains": [{"name": "d", "type": "string", "accepted_values": ["a"]}],
    "sources": [{"name": "erp", "schema": "raw-data 2024"}],
}


def _pointers(issues):
    return [field(issue, "pointer") for issue in issues]


def test_scalar_accepted_values_and_free_source_schema_are_valid():
    document = copy.deepcopy(BASE_DOCUMENT)
    issues = model_schema.validate(document)
    assert isinstance(issues, list)
    assert issues == [], "expected no issues, got " + repr(
        [(field(i, "pointer"), field(i, "message")) for i in issues]
    )


def test_list_item_in_column_accepted_values_is_reported():
    document = copy.deepcopy(BASE_DOCUMENT)
    document["entities"][0]["columns"][0]["accepted_values"] = ["a", ["b"]]
    issues = model_schema.validate(document)
    assert isinstance(issues, list)
    pointers = _pointers(issues)
    assert "/entities/0/columns/0/accepted_values/1" in pointers, repr(pointers)


def test_mapping_item_in_domain_accepted_values_is_reported():
    document = copy.deepcopy(BASE_DOCUMENT)
    document["domains"][0]["accepted_values"] = ["a", {"b": 1}]
    issues = model_schema.validate(document)
    assert isinstance(issues, list)
    pointers = _pointers(issues)
    assert "/domains/0/accepted_values/1" in pointers, repr(pointers)