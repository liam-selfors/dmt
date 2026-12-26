# hotdocs-criterion: sha256:9bc75b14632d937a284219283f61fb52388d75d3cf09eb99eeffb10ade22e948
"""AC-SCH-004: validation messages name the violated rule plainly (R-SCH-004)."""

import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def base_document():
    return {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "columns": [
                    {"name": "id", "type": "integer", "primary_key": True},
                    {"name": "region_id", "type": "integer"},
                ],
            }
        ],
    }


def messages_of(data):
    issues = model_schema.validate(data)
    assert isinstance(issues, list)
    return [field(issue, "message") for issue in issues]


def test_version_other_than_1():
    doc = base_document()
    doc["version"] = 2
    messages = messages_of(doc)
    assert "version must be 1" in messages, messages


def test_entity_missing_name():
    doc = base_document()
    del doc["entities"][0]["name"]
    messages = messages_of(doc)
    assert "missing required key name" in messages, messages


def test_foreign_key_on_delete_outside_enumeration():
    doc = base_document()
    doc["entities"][0]["foreign_keys"] = [
        {
            "columns": ["region_id"],
            "references": "ref('customer')",
            "on_delete": "explode",
        }
    ]
    messages = messages_of(doc)
    matching = [
        m for m in messages
        if isinstance(m, str) and m.startswith("must be one of") and "cascade" in m
    ]
    assert matching, messages


def test_entity_with_invalid_name():
    doc = base_document()
    doc["entities"][0]["name"] = "9x"
    messages = messages_of(doc)
    assert "invalid name 9x" in messages, messages


def test_column_with_invalid_reference():
    doc = base_document()
    doc["entities"][0]["columns"][1]["references"] = "ref(customer)"
    messages = messages_of(doc)
    assert "invalid reference ref(customer)" in messages, messages


def test_column_with_valid_source_reference_reports_no_issues():
    doc = copy.deepcopy(base_document())
    doc["entities"][0]["columns"][1]["references"] = 'source("erp", "regions")'
    issues = model_schema.validate(doc)
    assert issues == [], [
        (field(i, "pointer"), field(i, "message")) for i in issues
    ]