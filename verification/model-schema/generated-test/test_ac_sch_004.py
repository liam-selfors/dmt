# hotdocs-criterion: sha256:bfa155d8946ca09b8fa6e5e8d242c26044e9a4e19d51e6330bce0d89981249a4
import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def base_document():
    return {
        "version": 1,
        "sources": [
            {
                "name": "erp",
                "schema": "raw",
                "tables": [
                    {
                        "name": "regions",
                        "columns": [{"name": "id", "type": "integer"}],
                    }
                ],
            }
        ],
        "entities": [
            {
                "name": "customer",
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "region_id", "type": "integer"},
                ],
            }
        ],
    }


def messages(issues):
    assert isinstance(issues, list)
    return [field(issue, "message") for issue in issues]


def test_base_document_is_valid():
    assert model_schema.validate(base_document()) == []


def test_version_other_than_one():
    doc = base_document()
    doc["version"] = 2
    msgs = messages(model_schema.validate(doc))
    assert "version must be 1" in msgs, msgs


def test_entity_missing_name():
    doc = base_document()
    del doc["entities"][0]["name"]
    msgs = messages(model_schema.validate(doc))
    assert "missing required key name" in msgs, msgs


def test_foreign_key_on_delete_outside_enumeration():
    doc = base_document()
    doc["entities"][0]["foreign_keys"] = [
        {
            "columns": ["region_id"],
            "references": "source('erp', 'regions')",
            "on_delete": "explode",
        }
    ]
    msgs = messages(model_schema.validate(doc))
    matching = [m for m in msgs if m.startswith("must be one of") and "cascade" in m]
    assert matching, msgs


def test_entity_name_pattern_failure():
    doc = base_document()
    doc["entities"][0]["name"] = "9x"
    msgs = messages(model_schema.validate(doc))
    assert "invalid name 9x" in msgs, msgs


def test_column_invalid_reference():
    doc = base_document()
    doc["entities"][0]["columns"][1]["references"] = "ref(customer)"
    msgs = messages(model_schema.validate(doc))
    assert "invalid reference ref(customer)" in msgs, msgs


def test_column_source_reference_with_double_quotes_is_valid():
    doc = base_document()
    doc["entities"][0]["columns"][1]["references"] = 'source("erp", "regions")'
    issues = model_schema.validate(copy.deepcopy(doc))
    assert issues == [], messages(issues)