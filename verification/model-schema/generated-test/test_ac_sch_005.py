# hotdocs-criterion: sha256:7ac313d2ea0ab8956178d8ef5adde89b0044ae5d58f21f24e815a63e9b522603
import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


BASE = {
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


def pointers(issues):
    return [field(issue, "pointer") for issue in issues]


def test_scalar_accepted_values_and_free_source_schema_are_valid():
    doc = copy.deepcopy(BASE)
    issues = model_schema.validate(doc)
    assert isinstance(issues, list)
    assert issues == [], [
        (field(i, "pointer"), field(i, "message")) for i in issues
    ]


def test_list_item_in_column_accepted_values_is_reported():
    doc = copy.deepcopy(BASE)
    doc["entities"][0]["columns"][0]["accepted_values"] = ["a", ["b"]]
    issues = model_schema.validate(doc)
    assert isinstance(issues, list)
    assert issues, "expected at least one issue"
    assert "/entities/0/columns/0/accepted_values/1" in pointers(issues), pointers(
        issues
    )


def test_mapping_item_in_domain_accepted_values_is_reported():
    doc = copy.deepcopy(BASE)
    doc["domains"][0]["accepted_values"] = ["a", {"b": 1}]
    issues = model_schema.validate(doc)
    assert isinstance(issues, list)
    assert issues, "expected at least one issue"
    assert "/domains/0/accepted_values/1" in pointers(issues), pointers(issues)